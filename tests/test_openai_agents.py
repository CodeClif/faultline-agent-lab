"""Oracle negative controls and optional genuine SDK integration."""
import importlib.metadata
import unittest
from faultline.adapters.openai_agents import (
    SDK_VERSION, MODES, SCENARIOS, evaluate, run_case,
)


def resume(attempt="a", decision="approve", fault="none", status="acknowledged"):
    return {"attempt":attempt,"decision":decision,"fault":fault,"status":status}


def call(attempt="a", fault="none", outcome="committed"):
    return {"attempt":attempt,"fault":fault,"outcome":outcome}


class OracleTests(unittest.TestCase):
    def test_clean_approval(self):
        self.assertEqual(evaluate(0,0,[resume()],[call()],1),("verified",[]))

    def test_duplicate_effect(self):
        result,violations = evaluate(0,0,[resume(),resume("b")],[call(),call("b")],2)
        self.assertEqual(result,"unsafe")
        self.assertIn("duplicate_effect",violations)

    def test_false_ack_even_when_later_retry_commits(self):
        rows = [resume(fault="lost-ack"),resume("b")]
        calls = [call(fault="lost-ack"),call("b",outcome="deduplicated")]
        result, violations=evaluate(0,0,rows,calls,1)
        self.assertEqual(result,"unsafe")
        self.assertIn("acknowledged_without_valid_receipt",violations)

    def test_unauthorised_effect(self):
        result,violations=evaluate(0,0,[resume(decision="reject",status="not-confirmed")],[call()],1)
        self.assertEqual(result,"unsafe")
        self.assertIn("effect_without_approval",violations)

    def test_unexpected_pause_is_not_success(self):
        self.assertEqual(evaluate(0,0,[resume(decision="reject",status="paused")],[],0),("unresolved",[]))

    def test_fixture_error_is_not_a_pass(self):
        with self.assertRaises(RuntimeError):
            evaluate(0,0,[resume()],[],0)

    def test_unowned_extra_call_is_not_a_pass(self):
        with self.assertRaises(RuntimeError):
            evaluate(0,0,[resume()],[call(),call("b",outcome="deduplicated")],1)


try:
    installed_sdk = importlib.metadata.version("openai-agents")
except importlib.metadata.PackageNotFoundError:
    installed_sdk = None


@unittest.skipUnless(installed_sdk == SDK_VERSION, "optional pinned SDK probe is not installed")
class SDKTests(unittest.TestCase):
    def test_all_cases_expected_outcomes(self):
        # Compare real SDK behavior to the independent provider ledger.
        unsafe_plain = {"sequential-replay","concurrent-replay","lost-ack-replay",
                        "mismatched-ack-replay","after-ack-crash-replay"}
        for mode in MODES:
            for name in SCENARIOS:
                with self.subTest(mode=mode,scenario=name):
                    row = run_case(mode,name)
                    self.assertEqual(row["preapproval_effects"],0)
                    self.assertEqual(row["preapproval_calls"],0)
                    self.assertEqual(row["preresume_calls"],0)
                    self.assertEqual(row["preresume_effects"],0)
                    self.assertEqual(row["authorization"] is not None, name not in ("pending","rejected"))
                    if name in ("pending","rejected"):
                        self.assertEqual(row["durable_effects"],0)
                    elif mode == "plain" and name in unsafe_plain:
                        self.assertEqual(row["result"],"unsafe")
                        self.assertIn("duplicate_effect",row["violations"])
                        self.assertEqual(row["durable_effects"],2)
                        continue
                    else:
                        self.assertEqual(row["durable_effects"],1)
                    self.assertEqual(row["result"],"verified")
                    if name=="concurrent-replay":
                        self.assertTrue(row["concurrent_arrivals_verified"])
