"""Probe only public release queries in new isolated directories, never real rounds."""
import argparse
import hashlib
from pathlib import Path
import tempfile
from apcore.adapters.maef.release import inspect_release,ReleaseProbeReport,ReleaseQueryObservation
from apcore.adapters.maef.client import MaefClient,ProcessTransport


def snapshot(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
        for p in root.rglob("*") if p.is_file()}


def probe(entry,expected_tag=None):
    identity=inspect_release(entry,expected_tag)
    base=Path(tempfile.mkdtemp(prefix="oneagent-release-query-"))
    home=base/"runtime";work=base/"probe workspace"
    home.mkdir();work.mkdir()
    client=MaefClient(transport=ProcessTransport(cli_path=identity.entry,release_tag=identity.tag,
        runtime_root=home,workspace=work),timeout=15)
    before=snapshot(Path(identity.root))
    commands=(["help"],["work-loop","status","--run-id","oneagent-probe-missing","--run-dir",str(home/"run")],
        ["work-loop","budget-status","--run-id","oneagent-probe-missing","--run-dir",str(home/"run")],
        ["work-loop","report","--spec",str(work/"missing-spec.json"),"--format","json"],
        ["work-loop","evidence","--spec",str(work/"missing-spec.json"),"--format","json"])
    results=[]
    for argv in commands:
        result=client.call(*argv)
        results.append(ReleaseQueryObservation(argv=tuple(argv),exit_code=result.exit_code,outcome=result.outcome,data=result.data,stderr=result.stderr))
    return ReleaseProbeReport(identity=identity,observations=tuple(results),runtime_root=str(base),
        release_files_unchanged=before==snapshot(Path(identity.root)))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry",type=Path,required=True)
    parser.add_argument("--expected-tag")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    report=probe(args.entry,args.expected_tag)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(report.model_dump_json(indent=2),encoding="utf-8")
    print({"release":report.identity.tag,"exit_codes":[r.exit_code for r in report.observations],
        "release_files_unchanged":report.release_files_unchanged,"business_verification":report.business_verification,"output":str(args.output)})
    # Empty fixture lookups should never claim successful business observations.
    return int(not report.release_files_unchanged or report.observations[0].exit_code!=0 or any(r.exit_code==0 for r in report.observations[1:]))


if __name__=="__main__":
    raise SystemExit(main())
