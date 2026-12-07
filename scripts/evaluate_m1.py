"""Execute isolated M1 controls and explicitly report every remaining protocol gap."""
import argparse
from pathlib import Path
from apcore.eval.task_readiness import run_readiness


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    report=run_readiness(root/"docs/eval/one-agent-upgrade/I00/cases.json")
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(report.model_dump_json(indent=2),encoding="utf-8")
    totals={status:sum(c.control_verdict==status for c in report.cases) for status in ("passed","failed","not_run")}
    print({"controls":totals,"m1_status":report.m1_status,"report":str(args.output)})
    return int(totals["failed"]>0)


if __name__=="__main__":
    raise SystemExit(main())
