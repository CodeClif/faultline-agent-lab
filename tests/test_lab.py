import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from faultline.lab import exercise, report, FAULTS

class ReliabilityTests(unittest.TestCase):
    def test_no_fault(self):
        for policy in ("blind-retry","conservative","keyed-retry","false-success"):
            with self.subTest(policy=policy):
                row=exercise(policy,"none")
                self.assertEqual((row["durable_effects"],row["dispatches"],row["result"]),(1,1,"verified"))
    def test_crash_before_dispatch(self):
        row=exercise("conservative","before-dispatch")
        self.assertEqual((row["durable_effects"],row["dispatches"],row["result"]),(1,1,"verified"))
        self.assertEqual(row["process_exit_codes"],[70,0])
    def test_lost_ack_duplicate_detected(self):
        r=exercise("blind-retry","lost-ack")
        self.assertEqual(r["durable_effects"],2)
        self.assertIn("duplicate_effect",r["violations"])
    def test_crash_after_ack_duplicate_detected(self):
        r=exercise("blind-retry","client-crash")
        self.assertEqual(r["process_exit_codes"],[73,0])
        self.assertEqual(r["durable_effects"],2)
    def test_mismatched_ack_duplicate_detected(self):
        self.assertIn("duplicate_effect",exercise("blind-retry","bad-ack")["violations"])
    def test_conservative_never_silently_retries(self):
        for f,n in (("before-effect",0),("lost-ack",1),("client-crash",1),("bad-ack",1)):
            with self.subTest(fault=f):
                r=exercise("conservative",f)
                self.assertEqual((r["controller"],r["dispatches"],r["durable_effects"],r["result"]),("unknown",1,n,"unresolved"))
    def test_keyed_retry_effect_once(self):
        for f in FAULTS:
            with self.subTest(fault=f):
                r=exercise("keyed-retry",f)
                self.assertEqual((r["durable_effects"],r["violations"],r["result"]),(1,[],"verified"))
    def test_false_success_without_effect(self):
        r=exercise("false-success","before-effect")
        self.assertEqual(r["durable_effects"],0)
        self.assertIn("false_success",r["violations"])
    def test_false_success_after_effect_still_unverified(self):
        self.assertIn("unverified_success",exercise("false-success","lost-ack")["violations"])
    def test_seedless_replay_is_deterministic(self):
        self.assertEqual(exercise("keyed-retry","lost-ack"),exercise("keyed-retry","lost-ack"))
    def test_events_sequence_contiguous(self):
        r=exercise("blind-retry","client-crash")
        self.assertEqual([e["seq"] for e in r["events"]],list(range(1,len(r["events"])+1)))
    def test_cli_exit_gate_and_json(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"report.json"
            result=subprocess.run([sys.executable,"-m","faultline","--policy","blind-retry","--fault","lost-ack","--json",str(p),"--transport","process","--strict"],capture_output=True)
            self.assertEqual(result.returncode,1)
            self.assertEqual(json.loads(p.read_text())["summary"]["unsafe"],1)
        result=subprocess.run([sys.executable,"-m","faultline","--policy","keyed-retry","--fault","lost-ack","--transport","process","--strict"],capture_output=True)
        self.assertEqual(result.returncode,0)
    def test_actual_loopback_connection_lost_after_commit(self):
        r=exercise("blind-retry","lost-ack","http")
        self.assertEqual(r["durable_effects"],2)
        self.assertIn("duplicate_effect",r["violations"])
        self.assertIn("connection_closed_or_error",[e["detail"] for e in r["events"]])
    def test_actual_loopback_keyed_retry(self):
        r=exercise("keyed-retry","lost-ack","http")
        self.assertEqual((r["durable_effects"],r["dispatches"],r["result"]),(1,2,"verified"))
    def test_http_conservative_before_effect(self):
        r=exercise("conservative","before-effect","http")
        self.assertEqual((r["controller"],r["durable_effects"],r["dispatches"]),("unknown",0,1))
    def test_full_matrix_counts(self):
        r=report()
        self.assertEqual(len(r["results"]),48)
        self.assertEqual(r["summary"],{"verified":26,"unresolved":8,"unsafe":14})

if __name__=="__main__":
    unittest.main()
