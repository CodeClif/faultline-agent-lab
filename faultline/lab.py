"""Runs disposable child processes, then reads their durable state independently."""
from __future__ import annotations
from contextlib import closing, nullcontext
import argparse
import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

FAULTS = ("none","before-dispatch","before-effect","lost-ack","client-crash","bad-ack")
POLICIES = ("blind-retry","conservative","keyed-retry","false-success")
TRANSPORTS=("process","http")
SCHEMA = "faultline.report/v1"
EXPECTED_EXITS = {"none":0,"before-dispatch":70,"before-effect":0,"lost-ack":0,"client-crash":73,"bad-ack":0}

def read_rows(path, query):
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        return db.execute(query).fetchall()

def exercise(policy: str, fault: str, transport: str="process") -> dict:
    if policy not in POLICIES or fault not in FAULTS or transport not in TRANSPORTS:
        raise ValueError("unknown fixture policy or fault")
    with tempfile.TemporaryDirectory(prefix="faultline-") as d:
        root = Path(d)
        exits = []
        from .network import server
        with server(root/"provider.db") if transport=="http" else nullcontext(None) as port:
            for phase in (fault,"none"):
                args=[sys.executable,"-m","faultline.worker",d,policy,phase]
                if port is not None:
                    args.extend(["--fixture-port",str(port)])
                child = subprocess.run(args,cwd=str(Path(__file__).resolve().parent.parent),
                                       capture_output=True,text=True,timeout=15)
                exits.append(child.returncode)
                expected = EXPECTED_EXITS[phase]
                if child.returncode != expected:
                    raise RuntimeError(f"fixture unexpectedly exited {child.returncode}, wanted {expected}: {child.stderr}")
        events = [{"seq":seq,"event":kind,"detail":detail} for seq,kind,detail in
                  read_rows(root/"controller.db","SELECT seq,kind,detail FROM events ORDER BY seq")]
        state = read_rows(root/"controller.db","SELECT status FROM state WHERE task='sample'")
        effects = read_rows(root/"provider.db","SELECT seq,task FROM effects ORDER BY seq")
        status = state[0][0] if state else "new"
        count = len(effects)
        dispatches = sum(e["event"] == "dispatch_started" for e in events)
        violations = []
        if count > 1:
            violations.append("duplicate_effect")
        if status == "succeeded" and count != 1:
            violations.append("false_success")
        if status == "succeeded" and not any(e["event"]=="complete" and e["detail"]=="validated acknowledgement" for e in events):
            violations.append("unverified_success")
        # This is intentionally not a test that requires automatic completion
        # when a non-idempotent provider has an ambiguous submission.
        return {"transport":transport,"policy":policy,"fault":fault,"controller":status,"durable_effects":count,
                "dispatches":dispatches,"process_exit_codes":exits,
                "violations":violations,"events":events,
                "result":"unsafe" if violations else "unresolved" if status!="succeeded" else "verified"}

def report(policies=POLICIES, faults=FAULTS, transports=TRANSPORTS):
    results = [exercise(p,f,t) for t in transports for p in policies for f in faults]
    return {"schema":SCHEMA,"scope":"synthetic local reference workers; no AI model or external service",
            "results":results,"summary":{r:sum(x["result"]==r for x in results)
                       for r in ("verified","unresolved","unsafe")}}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--policy",choices=POLICIES+("all",),default="all")
    p.add_argument("--fault",choices=FAULTS+("all",),default="all")
    p.add_argument("--transport", choices=TRANSPORTS+("all",), default="all")
    p.add_argument("--json",type=Path,help="write the full machine-readable scenario report")
    p.add_argument("--strict", action="store_true", help="return nonzero if any case is unsafe or unresolved")
    a=p.parse_args(argv)
    out=report(POLICIES if a.policy=="all" else (a.policy,),FAULTS if a.fault=="all" else (a.fault,),TRANSPORTS if a.transport=="all" else (a.transport,))
    print(f"{'TRANSPORT':<9} {'POLICY':<16} {'FAULT':<17} {'EFFECTS':>7} {'RESULT':<11} STATE")
    for r in out["results"]:
        print(f"{r['transport']:<9} {r['policy']:<16} {r['fault']:<17} {r['durable_effects']:>7} {r['result']:<11} {r['controller']}")
    print("Summary:",out["summary"],"(synthetic fixtures only)")
    if a.json:
        a.json.write_text(json.dumps(out,indent=2)+"\n",encoding="utf-8",newline="\n")
    return 1 if a.strict and (out["summary"]["unsafe"] or out["summary"]["unresolved"]) else 0

if __name__=="__main__":
    raise SystemExit(main())
