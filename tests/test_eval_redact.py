"""业务机密脱敏规则的回归集。

守住三条线：
1. **配了的规则要真的生效**：客户名、金额、内部域名这些机器认不出来的东西，
   得靠主人自己把尺子配出来——配了就得管用；
2. **白名单放过的不能脱**：评测集要盯住的证据指针（行号、错误码、commit sha）
   被抹掉，等于把要测的东西测没了；
3. **规则名不能泄密**：备注要进版本管理，把客户名写进"命中了哪条规则"，
   等于脱敏脱了个寂寞。
"""
from __future__ import annotations

import json
from pathlib import Path

from langchain_core.messages import HumanMessage

from apcore.eval import cases as case_mod
from apcore.eval import redact as redact_mod
from apcore.eval.spec import EvalCase
from apcore.settings import get_settings, load_redact_config

RULES_YAML = """keywords:
  - 某某科技有限公司
  - 内部代号Alpha
patterns:
  - name: 金额
    regex: '\\d{1,3}(?:,\\d{3})+\\.\\d{2}\\s*元'
  - name: 工号
    regex: 'EMP\\d{6}'
domains:
  - .internal.corp
keep:
  - 'EMP\\d{6}'
  - '\\b\\d+:\\d+\\b'
  - '\\b[0-9a-f]{7,40}\\b'
"""


def _policy(tmp_path: Path, monkeypatch) -> redact_mod.RedactPolicy:
    """用一份临时规则文件编出脱敏口径（不动主人配的那份）。"""
    cfg = tmp_path / "redact.yaml"
    cfg.write_text(RULES_YAML, encoding="utf-8")
    monkeypatch.setenv("AP_REDACT_CONFIG", str(cfg))
    get_settings.cache_clear()
    load_redact_config.cache_clear()
    return redact_mod.load_policy()


def test_keywords_are_redacted(tmp_path, monkeypatch):
    """配了的关键词必须被脱掉。"""
    policy = _policy(tmp_path, monkeypatch)
    out, hits = redact_mod.redact_text_with_hits(
        "客户是 某某科技有限公司，代号是 内部代号Alpha。", policy
    )
    assert "某某科技有限公司" not in out
    assert "内部代号Alpha" not in out
    assert "<关键词>" in out
    assert hits, "没记下命中了哪条规则"


def test_patterns_are_redacted(tmp_path, monkeypatch):
    """配了的正则必须被脱掉。"""
    policy = _policy(tmp_path, monkeypatch)
    out, hits = redact_mod.redact_text_with_hits("这笔 1,234.56 元 要走审批。", policy)
    assert "1,234.56" not in out
    assert "<匹配>" in out
    assert hits


def test_internal_domains_are_redacted(tmp_path, monkeypatch):
    """内部域名整段脱掉。"""
    policy = _policy(tmp_path, monkeypatch)
    out, _hits = redact_mod.redact_text_with_hits(
        "内网在 db.internal.corp 上，备用的在 backup.internal.corp。", policy
    )
    assert "internal.corp" not in out
    assert out.count("<域名>") == 2


def test_keep_whitelist_is_not_redacted(tmp_path, monkeypatch):
    """白名单放过的内容不脱：工号在 keep 里，就要留下。"""
    policy = _policy(tmp_path, monkeypatch)
    out, _hits = redact_mod.redact_text_with_hits("工号 EMP123456 出错。", policy)
    assert "EMP123456" in out


def test_evidence_pointers_survive_redaction(tmp_path, monkeypatch):
    """证据指针（行号、sha、错误码）必须原样保留——评测集要盯的就是它们。"""
    policy = _policy(tmp_path, monkeypatch)
    out, _hits = redact_mod.redact_text_with_hits(
        "见 src/apcore/graph.py:42 与 commit a1b2c3d4e5f6a7b8，"
        "错误码 ERR_PAY_4100，客户是 某某科技有限公司。",
        policy,
    )
    assert "src/apcore/graph.py:42" in out
    assert "a1b2c3d4e5f6a7b8" in out
    assert "ERR_PAY_4100" in out
    assert "某某科技有限公司" not in out


def test_builtin_tech_redaction_still_works(tmp_path, monkeypatch):
    """配置是加法，不是替换：内置的技术凭据脱敏不受影响。"""
    policy = _policy(tmp_path, monkeypatch)
    out, _hits = redact_mod.redact_text_with_hits(
        "密钥是 sk-plaintext-secret-999，邮箱 a@b.com。", policy
    )
    assert "sk-plaintext-secret-999" not in out
    assert "a@b.com" not in out


def test_rule_names_do_not_leak_the_secret(tmp_path, monkeypatch):
    """规则名不能带上被脱掉的内容——备注要进版本管理。"""
    policy = _policy(tmp_path, monkeypatch)
    _out, hits = redact_mod.redact_text_with_hits(
        "客户是 某某科技有限公司，内网 db.internal.corp。", policy
    )
    joined = " ".join(hits)
    assert "某某科技有限公司" not in joined, "规则名里漏了客户名"
    assert "internal.corp" not in joined, "规则名里漏了内部域名"


def test_hit_rules_are_recorded_in_sample_notes(tmp_path, monkeypatch):
    """命中的规则要记进样本备注——人一看就知道原来那里有什么。"""
    _policy(tmp_path, monkeypatch)
    samples = tmp_path / "samples"
    real_dir = samples / "real"
    real_dir.mkdir(parents=True)
    case = EvalCase(
        case_id="real-redact-demo",
        title="脱敏自检样本",
        profile="m27",
        messages=[HumanMessage(content="客户是 某某科技有限公司")],
        facts=[],
        source="real",
    )
    path = case_mod.save_real_case(case, real_dir)
    blob = path.read_text(encoding="utf-8")
    assert "某某科技有限公司" not in blob, "落盘时没脱敏"
    data = json.loads(blob)
    assert "脱敏命中规则" in data["notes"], data["notes"]
    assert "关键词" in data["notes"], data["notes"]


def test_broken_regex_does_not_break_redaction(tmp_path, monkeypatch):
    """规则写错了不该让整条脱敏链路崩掉——跳过这一条，其余照常。"""
    cfg = tmp_path / "redact.yaml"
    cfg.write_text(
        "keywords:\n  - 某某科技\npatterns:\n  - name: 坏规则\n    regex: '([unclosed'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("AP_REDACT_CONFIG", str(cfg))
    get_settings.cache_clear()
    load_redact_config.cache_clear()
    try:
        out, _hits = redact_mod.redact_text_with_hits("客户是 某某科技。")
        assert "某某科技" not in out, "坏规则把整条链路带崩了"
    finally:
        monkeypatch.delenv("AP_REDACT_CONFIG", raising=False)
        get_settings.cache_clear()
        load_redact_config.cache_clear()


def test_default_config_exists_and_loads():
    """仓库里那份规则文件必须在、且能读（主人随时要改它）。"""
    path = get_settings().project_root / "config" / "redact.yaml"
    assert path.exists(), f"缺少脱敏规则文件：{path}"
    raw = load_redact_config()
    assert isinstance(raw, dict)
    for key in ("keywords", "patterns", "domains", "keep"):
        assert key in raw, f"规则文件里少了 {key} 段"
