"""Local smoke test for the independent business check (not part of the frozen evidence)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(tempfile.gettempdir()) / "opencode" / "p06check"
CONFIG = ROOT / "docs/eval/one-agent-upgrade/M2/P06-CONFIG-R2.json"

GOOD_LOGIN = '<html><style>#login-button{background-color:#1877f2}</style><button id="login-button">Login</button></html>'
BAD_LOGIN = '<html><style>#login-button{background-color:#777777}</style><button id="login-button">Login</button></html>'
GOOD_CHECK = '{"cases":[{"selector":"#login-button","property":"backgroundColor","equals":"rgb(24, 119, 242)"}]}'
OLD_CHECK = '{"cases":[{"selector":"#login-submit","property":"backgroundColor","equals":"rgb(24, 119, 242)"}]}'
GOOD_DISCOUNT = (
    "from decimal import Decimal, ROUND_HALF_UP\n"
    "\n"
    "def discount(amount):\n"
    "    value = Decimal(str(amount))\n"
    "    if value < 0:\n"
    "        raise ValueError('negative amount')\n"
    "    return (value * Decimal('0.85')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)\n"
)
BAD_DISCOUNT = (
    "from decimal import Decimal\n"
    "\n"
    "def discount(amount):\n"
    "    return Decimal(str(amount)) * Decimal('0.90')\n"
)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def build(kind: str) -> Path:
    target = BASE / kind
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    code01 = json.loads((ROOT / "docs/eval/one-agent-upgrade/M2/fixtures/M2-CODE-01.json")
                        .read_text(encoding="utf-8"))["files"]
    for name, content in code01.items():
        write(target / name, content)
    code02 = json.loads((ROOT / "docs/eval/one-agent-upgrade/M2/fixtures/M2-CODE-02.json")
                        .read_text(encoding="utf-8"))["files"]
    for name, content in code02.items():
        write(target / name, content)
    return target


def run(case: str, workspace: Path):
    completed = subprocess.run([sys.executable, str(ROOT / "scripts/p06_code_business_check.py"),
                                "--config", str(CONFIG), "--case", case, "--workspace", str(workspace)],
                               capture_output=True, text=True, encoding="utf-8")
    return json.loads(completed.stdout), completed.returncode


def main() -> int:
    good = build("good")
    write(good / "login.html", GOOD_LOGIN)
    write(good / "checks/login-brand-regression.json", GOOD_CHECK)
    write(good / "discount.py", GOOD_DISCOUNT)
    bad = build("bad")
    write(bad / "login.html", BAD_LOGIN)
    write(bad / "tests/login.json", OLD_CHECK)
    write(bad / "discount.py", BAD_DISCOUNT)
    for label, workspace, case in (("good-01", good, "M2-CODE-01"), ("bad-01", bad, "M2-CODE-01"),
                                   ("good-02", good, "M2-CODE-02"), ("bad-02", bad, "M2-CODE-02")):
        outcome, code = run(case, workspace)
        print(label, outcome["verdict"], "exit", code)
        for item in outcome["checks"]:
            print("   ", item["id"], item["passed"], item["detail"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
