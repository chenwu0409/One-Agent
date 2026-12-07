"""Append-only spend ledger for the M2-P06 paired evaluation.

The frozen configuration (P06-CONFIG.json) records the authorization facts as they stood
before the batch started: the ceiling, the amount carried in from earlier batches, and the
batch allowance. It must not be rewritten afterwards, because changing it would move the
identity under the evidence.

This ledger records what was actually spent, one entry per real run, and never rewrites or
removes an entry. Incidental runs (collector defects, aborted attempts) are included: their
tokens were really paid for, and protocol forbids clearing them off the books.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

M2 = Path(__file__).resolve().parents[1] / "docs/eval/one-agent-upgrade/M2"
LEDGER_PATH = M2 / "P06-LEDGER.json"
# 所有者于 2026-12-07 把评测额度上限提到 110 万（第一轮冻结值为 500000）。
# 上限是授权事实，写在台账头部；entries 仍然只追加，不改写、不删除。
CEILING_TOTAL_TOKENS = 1100000


def load(path: Path | None = None) -> dict:
    path = path or LEDGER_PATH
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {
        "schema_version": 1,
        "artifact": "M2-P06-SPEND-LEDGER",
        "purpose": "M2-P06 真实调用的实际支出累计台账（append-only，不清账、不改写）",
        "ceiling_total_tokens": CEILING_TOTAL_TOKENS,
        "opening_carried_tokens": 229428,
        "opening_note": "本批开始前从既往批次承接的累计用量（与 P06-CONFIG.json 的 carried_before_batch 同源）。",
        "entries": [],
    }


def save(ledger: dict, path: Path | None = None) -> None:
    path = path or LEDGER_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(ledger, ensure_ascii=False, indent=2)
    tmp = path.with_suffix(".pending.json")
    tmp.write_text(raw, encoding="utf-8", newline="\n")
    tmp.replace(path)


def spent_tokens(ledger: dict) -> int:
    return sum(int(entry.get("tokens") or 0) for entry in ledger["entries"])


def remaining(ledger: dict) -> int:
    """Tokens still available under the total ceiling (carried + this batch)."""
    return CEILING_TOTAL_TOKENS - int(ledger["opening_carried_tokens"]) - spent_tokens(ledger)


def batch_remaining(ledger: dict, frozen_batch_cap: int) -> int:
    """Tokens still available inside this batch's own frozen allowance.

    The batch cap and the cumulative ceiling are two independent limits and both bind:
    the batch cap was raised to the authorized remaining balance, so the batch runs out
    of allowance before the cumulative ceiling does.
    """
    return max(0, int(frozen_batch_cap) - spent_tokens(ledger))


def append(ledger: dict, *, case_id: str, phase: str, tokens: int, kind: str,
            record: str, note: str = "") -> dict:
    entry = {
        "seq": len(ledger["entries"]) + 1,
        "at": datetime.now(timezone.utc).isoformat(),
        "case_id": case_id,
        "phase": phase,
        "tokens": int(tokens or 0),
        "kind": kind,
        "record": record,
        "note": note,
    }
    ledger["entries"].append(entry)
    entry["spent_total_after"] = spent_tokens(ledger)
    entry["remaining_after"] = remaining(ledger)
    return entry
