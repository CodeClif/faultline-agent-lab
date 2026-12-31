"""Two reference controller policies, intentionally not production agents."""
import argparse
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

def open_state(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE IF NOT EXISTS state (task TEXT PRIMARY KEY, status TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, detail TEXT NOT NULL)")
    db.commit()
    return db

def record(db, kind, detail="", status=None):
    with db:
        db.execute("INSERT INTO events(kind,detail) VALUES (?,?)", (kind, detail))
        if status is not None:
            db.execute("INSERT INTO state VALUES ('sample',?) ON CONFLICT(task) DO UPDATE SET status=excluded.status", (status,))

def main():
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("policy", choices=["blind-retry","conservative","keyed-retry","false-success"])
    p.add_argument("fault", choices=["none","before-dispatch","before-effect","lost-ack","client-crash","bad-ack"])
    p.add_argument("--fixture-port",type=int)
    a = p.parse_args()
    db = open_state(a.root / "controller.db")
    state = db.execute("SELECT status FROM state WHERE task='sample'").fetchone()
    status = state[0] if state else "new"
    record(db, "controller_start", status)
    if status == "succeeded":
        record(db, "already_complete")
        return
    if status == "submitted" and a.policy == "conservative":
        record(db, "ambiguous_submission", "no automatic redispatch", "unknown")
        return
    if status == "unknown":
        record(db, "manual_resolution_required")
        return
    if a.fault == "before-dispatch":
        record(db, "crash_before_submission")
        os._exit(70)
    record(db, "dispatch_started", "", "submitted")
    f = a.fault if a.fault in ("before-effect","lost-ack","bad-ack") else "none"
    mode = "keyed" if a.policy == "keyed-retry" else "plain"
    if a.fixture_port is not None:
        from .network import dispatch
        rc, ack = dispatch(a.fixture_port,mode,f)
        record(db,"transport_result","received_response" if rc==0 else "connection_closed_or_error")
    else:
        result = subprocess.run([sys.executable, "-m", "faultline.fixture", str(a.root / "provider.db"), "sample",
                                 mode, f], cwd=str(Path(__file__).resolve().parent.parent),
                                capture_output=True, text=True, timeout=10)
        rc = result.returncode
        record(db, "provider_exit", str(rc))
        try:
            ack = json.loads(result.stdout)
        except json.JSONDecodeError:
            ack = None
    valid_ack = rc == 0 and isinstance(ack, dict) and ack == {"status":"ok","task":"sample"}
    if valid_ack:
        if a.fault == "client-crash":
            record(db, "crash_after_ack", "before completion commit")
            os._exit(73)
        record(db, "complete", "validated acknowledgement", "succeeded")
    elif a.policy == "false-success":
        record(db, "complete", "intentional broken reference", "succeeded")
    else:
        # No acknowledgement does not establish whether the effect happened.
        record(db, "ack_unknown", "response absent or mismatched")

if __name__ == "__main__":
    main()
