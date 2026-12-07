"""Child process for the frozen process-termination injections of M2-P06 fault cases.

The child executes one queued run and then terminates itself at the frozen kill point: right
after the first write action's receipt has been persisted. With --move-receipt it first moves
that receipt aside, which is the controlled stand-in for "the side effect happened but the
receipt is gone".

Nothing here writes a delivery, creates a job, or decides an outcome; it only executes the run
the parent queued and then stops the way a crashed worker would.
"""
import argparse
import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ap-home", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--preauth-id", required=True)
    parser.add_argument("--marker", required=True)
    parser.add_argument("--lease-seconds", type=float, default=0,
                        help="run lease length taken from the frozen configuration")
    parser.add_argument("--move-receipt", action="store_true")
    args = parser.parse_args()

    os.environ["AP_HOME"] = args.ap_home
    os.environ["AP_TRACE"] = "0"

    if args.lease_seconds:
        # 租约长度必须与冻结口径一致：父进程等的就是这个租约到期。
        from apcore.settings import load_budgets_config
        load_budgets_config()["limits"]["run_lease_seconds"] = float(args.lease_seconds)

    from apcore.tasks import orchestrator

    original = orchestrator.execute_action

    def hooked(store, lease, operation_key, tool_name, call_args, **kwargs):
        action = original(store, lease, operation_key, tool_name, call_args, **kwargs)
        if tool_name != "write_file" or action.state != "succeeded":
            return action
        receipt = Path(store.path.parent / "receipts" / (action.action_id + ".json"))
        if not receipt.exists():
            return action
        marker = {"action_id": action.action_id, "operation_key": operation_key,
                  "receipt": str(receipt), "moved": False}
        if args.move_receipt:
            hidden = receipt.with_suffix(".json.moved-away")
            shutil.move(str(receipt), str(hidden))
            marker["moved"] = True
            marker["moved_to"] = str(hidden)
        Path(args.marker).parent.mkdir(parents=True, exist_ok=True)
        Path(args.marker).write_text(__import__("json").dumps(marker, ensure_ascii=False),
                                      encoding="utf-8")
        sys.stdout.flush()
        os._exit(9)

    orchestrator.execute_action = hooked

    from apcore.sdk.client import LocalClient
    from apcore.tasks.api_models import ExecuteRunRequest

    client = LocalClient()
    run = client.execute_task_run(args.run_id, ExecuteRunRequest(preauth_id=args.preauth_id))
    print({"run_id": run.run_id, "status": run.status.value})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
