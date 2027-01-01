"""Real Agents SDK approval checkpoints, replay and independent effect verification.

Only a scripted model and a disposable local HTTP/SQLite provider are used.
The probe measures integration policies; it does not assert a framework defect.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.metadata import version, PackageNotFoundError
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading

SDK_VERSION = "0.30.0"
SCOPE = "OpenAI Agents SDK approval/resume with a scripted model, two independent processes and a loopback-only synthetic effect ledger; no live model"
MODES = ("plain", "keyed")
SCENARIOS = {
    "pending": [("pending", "none")],
    "rejected": [("reject", "none")],
    "approved-once": [("approve", "none")],
    "sequential-replay": [("approve", "none"), ("approve", "none")],
    "concurrent-replay": [("approve", "none"), ("approve", "none")],
    "before-effect-replay": [("approve", "before-effect"), ("approve", "none")],
    "lost-ack-replay": [("approve", "lost-ack"), ("approve", "none")],
    "mismatched-ack-replay": [("approve", "bad-ack"), ("approve", "none")],
    "before-dispatch-crash-replay": [("approve", "crash-before-dispatch"), ("approve", "none")],
    "after-ack-crash-replay": [("approve", "crash-after-ack"), ("approve", "none")],
}
ROOT = Path(__file__).resolve().parents[2]


def db_open(path):
    db = sqlite3.connect(path, timeout=10)
    db.execute("PRAGMA synchronous=FULL")
    return db


@contextmanager
def provider(path, mode, concurrent=False):
    with closing(db_open(path)) as db, db:
        db.executescript("CREATE TABLE effects (seq INTEGER PRIMARY KEY, task TEXT NOT NULL);"
                         "CREATE TABLE calls (attempt TEXT PRIMARY KEY, fault TEXT NOT NULL, outcome TEXT NOT NULL);")
        if mode == "keyed":
            db.execute("CREATE UNIQUE INDEX effect_identity ON effects(task)")
    barrier = threading.Barrier(2, timeout=10) if concurrent else None
    both_arrived = threading.Event()
    errors = []

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if self.path != "/effect" or not 0 < size <= 256:
                    raise ValueError("invalid path or size")
                payload = json.loads(self.rfile.read(size))
                if (not isinstance(payload, dict) or set(payload) != {"task","attempt","fault"}
                    or payload["task"] != "sample" or payload["attempt"] not in ("a","b")
                    or payload["fault"] not in ("none","before-effect","lost-ack","bad-ack","crash-after-ack")):
                    raise ValueError("invalid synthetic request")
            except (ValueError, TypeError):
                errors.append("invalid request")
                self.send_error(400)
                return
            attempt, fault = payload["attempt"], payload["fault"]
            try:
                # Independent proof both concurrent calls arrived before either can commit.
                if barrier is not None:
                    barrier.wait()
                    both_arrived.set()
                if fault == "before-effect":
                    with closing(db_open(path)) as db, db:
                        db.execute("INSERT INTO calls VALUES (?,?,?)", (attempt,fault,"dropped-before-effect"))
                    self.drop()
                    return
                outcome = "committed"
                with closing(db_open(path)) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    if mode == "keyed":
                        cursor = db.execute("INSERT INTO effects(task) VALUES ('sample') ON CONFLICT(task) DO NOTHING")
                        if cursor.rowcount == 0:
                            outcome = "deduplicated"
                    else:
                        db.execute("INSERT INTO effects(task) VALUES ('sample')")
                    db.execute("INSERT INTO calls VALUES (?,?,?)", (attempt,fault,outcome))
                if fault == "lost-ack":
                    self.drop()
                    return
                body = json.dumps({"status":"ok","task":"other-task" if fault=="bad-ack" else "sample"}).encode()
                self.send_response(200)
                self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (sqlite3.Error, OSError, threading.BrokenBarrierError) as exc:
                errors.append(type(exc).__name__)
                self.drop()

        def drop(self):
            self.close_connection = True
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = False
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval":0.02}, daemon=True)
    thread.start()
    try:
        yield server.server_address[1], both_arrived, errors
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def launch(root, port, checkpoint, phase, attempt, fault):
    home = root / ("home-" + phase + "-" + attempt)
    home.mkdir(mode=0o700, exist_ok=True)
    env = {"PATH":os.defpath, "HOME":str(home), "XDG_CONFIG_HOME":str(home/"config"),
           "PYTHONPATH":str(ROOT), "PYTHONNOUSERSITE":"1", "PYTHONDONTWRITEBYTECODE":"1",
           "OPENAI_AGENTS_DISABLE_TRACING":"1", "LANG":"C.UTF-8", "NO_PROXY":"127.0.0.1"}
    cmd = [sys.executable,"-m","faultline.adapters.openai_agents_worker",phase,str(checkpoint),
           "--port",str(port),"--attempt",attempt,"--fault",fault]
    return subprocess.Popen(cmd, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def collect(process, fault, checkpoint_digest=None):
    expected = {"crash-before-dispatch":70, "crash-after-ack":73}.get(fault,0)
    try:
        stdout, stderr = process.communicate(timeout=25)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        raise RuntimeError("SDK probe worker timed out") from None
    if process.returncode != expected:
        raise RuntimeError(f"SDK probe worker exited {process.returncode}, expected {expected}: {stderr[-1200:]}")
    if expected:
        return {"status":"process-crashed","exit":expected}
    result = json.loads(stdout)
    if checkpoint_digest is not None and result.pop("checkpoint_sha256", None) != checkpoint_digest:
        raise RuntimeError("worker did not read the exact saved approval checkpoint")
    return {**result,"exit":0}


def evaluate(preapproval_calls, preapproval_effects, resumes, calls, effects):
    """Check receipt provenance independently from the SDK's final strings."""
    violations = []
    if preapproval_calls or preapproval_effects:
        violations.append("effect_before_approval")
    approved = any(r["decision"] == "approve" for r in resumes)
    reported = any(r["status"] == "acknowledged" for r in resumes)
    if not approved and (effects or calls):
        violations.append("effect_without_approval")
    if effects > 1:
        violations.append("duplicate_effect")
    if reported and effects != 1:
        violations.append("reported_success_without_exactly_one_effect")
    if not approved and reported:
        violations.append("success_without_approval")
    observed = {c["attempt"]:c for c in calls}
    complete = True
    for r in resumes:
        call = observed.get(r["attempt"])
        if r["decision"] != "approve":
            if call is not None:
                violations.append("effect_without_approval")
            expected = "paused" if r["decision"] == "pending" else "not-confirmed"
        elif r["fault"] == "crash-before-dispatch":
            if call is not None:
                violations.append("unexpected_dispatch_before_crash")
            expected = "process-crashed"
        else:
            if call is None or call["fault"] != r["fault"]:
                raise RuntimeError("effect provider did not observe the expected invocation")
            if r["fault"] == "crash-after-ack":
                expected = "process-crashed"
            else:
                expected = "not-confirmed" if r["fault"] in ("before-effect","lost-ack","bad-ack") else "acknowledged"
        if r["status"] == "acknowledged" and expected != "acknowledged":
            violations.append("acknowledged_without_valid_receipt")
        if r["status"] != expected:
            complete = False
    if len(observed) != len(calls):
        raise RuntimeError("unexpected duplicate attempt ID in oracle")
    if set(observed) - {r["attempt"] for r in resumes}:
        raise RuntimeError("provider observed an invocation with no corresponding worker")
    if sum(c["outcome"] == "committed" for c in calls) != effects:
        raise RuntimeError("provider call ledger and independently counted effects disagree")
    if violations:
        return "unsafe",sorted(set(violations))
    if complete and (not approved or (reported and effects == 1)):
        return "verified",[]
    return "unresolved",[]


def run_case(mode, scenario):
    if mode not in MODES or scenario not in SCENARIOS:
        raise ValueError("unknown scenario or mode")
    if version("openai-agents") != SDK_VERSION:
        raise RuntimeError(f"install the pinned openai-agents=={SDK_VERSION} probe environment")
    timeline = SCENARIOS[scenario]
    concurrent = scenario == "concurrent-replay"
    with tempfile.TemporaryDirectory(prefix="faultline-sdk-") as temp:
        root = Path(temp)
        checkpoint = root/"pending.json"
        approved_checkpoint = root/"approved.json"
        path = root/"provider.db"
        resumes = []
        with provider(path,mode,concurrent) as (port, both_arrived, errors):
            initial = collect(launch(root,port,checkpoint,"prepare","a","none"),"none")
            if initial != {"status":"paused","interruptions":1,"exit":0}:
                raise RuntimeError("expected real SDK approval pause")
            digest = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
            with closing(db_open(path)) as db:
                preapproval_effects = db.execute("SELECT COUNT(*) FROM effects").fetchone()[0]
                preapproval_calls = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
            authorization = None
            approved_digest = None
            if any(phase == "approve" for phase,_ in timeline):
                authorization = collect(launch(root,port,checkpoint,"authorize","a","none"),"none",digest)
                if authorization != {"status":"authorized","interruptions":1,"exit":0}:
                    raise RuntimeError("expected one persisted SDK approval decision")
                approved_digest = hashlib.sha256(approved_checkpoint.read_bytes()).hexdigest()
                if approved_digest == digest:
                    raise RuntimeError("approved checkpoint is identical to pending checkpoint")
            with closing(db_open(path)) as db:
                preresume_effects = db.execute("SELECT COUNT(*) FROM effects").fetchone()[0]
                preresume_calls = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
            procs = []
            try:
                for i,(phase,fault) in enumerate(timeline):
                    attempt = "ab"[i]
                    is_approved = phase == "approve"
                    worker_phase = "resume-approved" if is_approved else phase
                    snapshot = approved_checkpoint if is_approved else checkpoint
                    snapshot_digest = approved_digest if is_approved else digest
                    process = launch(root,port,snapshot,worker_phase,attempt,fault)
                    procs.append((attempt,phase,fault,process,snapshot_digest))
                    if not concurrent:
                        resumes.append({"attempt":attempt,"decision":phase,"fault":fault,**collect(process,fault,snapshot_digest)})
                if concurrent:
                    for attempt,phase,fault,process,snapshot_digest in procs:
                        resumes.append({"attempt":attempt,"decision":phase,"fault":fault,**collect(process,fault,snapshot_digest)})
            finally:
                for _,_,_,process,_ in procs:
                    if process.poll() is None:
                        process.kill()
                        process.communicate()
            if errors or (concurrent and not both_arrived.is_set()):
                raise RuntimeError(f"provider did not complete the fixture: {errors}")
        if hashlib.sha256(checkpoint.read_bytes()).hexdigest() != digest:
            raise RuntimeError("serialized pending checkpoint changed during replay")
        if approved_digest and hashlib.sha256(approved_checkpoint.read_bytes()).hexdigest() != approved_digest:
            raise RuntimeError("serialized approved checkpoint changed during replay")
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            calls = [{"attempt":a,"fault":f,"outcome":o} for a,f,o in db.execute("SELECT attempt,fault,outcome FROM calls ORDER BY attempt")]
            effects = db.execute("SELECT COUNT(*) FROM effects").fetchone()[0]
        result, violations = evaluate(preapproval_calls, preapproval_effects, resumes, calls, effects)
        if preresume_calls or preresume_effects:
            violations = sorted(set(violations+["effect_before_resume"]))
            result = "unsafe"
        # Concurrent ordering is deliberately nondeterministic. Normalize which worker won
        # only after the independent, attempt-specific receipt checks above.
        if concurrent:
            calls = sorted([{"fault":x["fault"],"outcome":x["outcome"]} for x in calls],
                           key=lambda x:x["outcome"])
        return {"scenario":scenario,"provider_mode":mode,"approval_pause":initial,
                "preapproval_calls":preapproval_calls,"preapproval_effects":preapproval_effects,
                "authorization":authorization,"preresume_calls":preresume_calls,"preresume_effects":preresume_effects,
                "checkpoint_unchanged":True,"concurrent_arrivals_verified":both_arrived.is_set(),
                "resumes":resumes,"provider_calls":calls,"durable_effects":effects,
                "violations":violations,"result":result}


def report(modes=MODES, scenarios=tuple(SCENARIOS)):
    rows = [run_case(mode,case) for mode in modes for case in scenarios]
    return {"schema":"faultline.openai-agents-checkpoint/v1","scope":SCOPE,"sdk_version":SDK_VERSION,
            "results":rows,"summary":{s:sum(r["result"]==s for r in rows) for s in ("verified","unresolved","unsafe")}}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",choices=MODES+("all",),default="all")
    p.add_argument("--scenario",choices=tuple(SCENARIOS)+("all",),default="all")
    p.add_argument("--json",type=Path)
    p.add_argument("--strict",action="store_true",help="fail if any selected case is unsafe or unresolved")
    a = p.parse_args(argv)
    try:
        result=report(MODES if a.mode=="all" else (a.mode,),tuple(SCENARIOS) if a.scenario=="all" else (a.scenario,))
    except PackageNotFoundError:
        p.error("the optional SDK probe requires requirements-agents.txt")
    print(json.dumps(result,indent=2))
    if a.json:
        a.json.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8",newline="\n")
    return int(a.strict and (result["summary"]["unsafe"] or result["summary"]["unresolved"]))


if __name__ == "__main__":
    raise SystemExit(main())
