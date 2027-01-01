import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from faultline.reporting import EXPLANATIONS, normalize, render

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "docs/baseline-report.json"
SDK = ROOT / "docs/evidence/openai-agents-checkpoints.json"
SWARM = ROOT / "docs/evidence/agentswarm-public-main.json"

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

class ReportTests(unittest.TestCase):
    def test_supported_reports(self):
        for path, expected in (
            (BASE, {"verified":26,"unresolved":8,"unsafe":14}),
            (SDK, {"verified":15,"unresolved":0,"unsafe":5}),
            (SWARM, {"verified":2,"not-confirmed":1,"finding":3}),
        ):
            with self.subTest(path=path):
                body = path.read_bytes()
                data = load(path)
                self.assertEqual(normalize(data)[-1], expected)
                digest = hashlib.sha256(body).hexdigest()
                report = render(data, digest)
                self.assertIn(digest, report)
                self.assertEqual(report, render(data, digest))
                self.assertIn("does not authenticate", report)

    def test_tampered_summary_and_duplicate_are_rejected(self):
        for mutation in ("summary", "duplicate", "status", "effects", "schema", "empty"):
            with self.subTest(mutation=mutation):
                data = load(BASE)
                if mutation == "summary":
                    data["summary"]["verified"] += 1
                elif mutation == "duplicate":
                    data["results"].append(copy.deepcopy(data["results"][0]))
                elif mutation == "status":
                    data["results"][0]["result"] = "unsafe"
                elif mutation == "effects":
                    data["results"][0]["durable_effects"] = 2
                elif mutation == "schema":
                    data["schema"] = "unknown"
                else:
                    data["results"] = []
                with self.assertRaises(ValueError):
                    normalize(data)

    def test_known_findings_have_plain_language_explanations(self):
        for path in (BASE, SDK, SWARM):
            data = load(path)
            for row in data["results"]:
                for finding in row.get("violations", row.get("findings", [])):
                    self.assertIn(finding, EXPLANATIONS)

    def test_verified_sdk_without_expected_effect_is_rejected(self):
        data = load(SDK)
        data["results"][2]["durable_effects"] = 0
        with self.assertRaises(ValueError):
            normalize(data)

    def test_untrusted_text_cannot_create_markup(self):
        data = load(BASE)
        data["scope"] = "<script>alert(1)</script>\n[click](https://example.com) |"
        data["results"][0]["policy"] = "x|y"
        report = render(data, "0"*64)
        self.assertNotIn("<script>", report)
        self.assertNotIn("[click]", report)
        self.assertIn("x&#124;y", report)

    def test_swarm_inconsistent_terminal_rejected(self):
        data = load(SWARM)
        data["results"][0]["observed_terminal"] = False
        with self.assertRaises(ValueError):
            normalize(data)

    def test_render_cli_preserves_input_and_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/"report.md"
            cmd = [sys.executable, "-m", "faultline", "render", str(BASE), "--output", str(output)]
            before = BASE.read_bytes()
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            original = output.read_bytes()
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 2)
            self.assertEqual(output.read_bytes(), original)
            self.assertEqual(BASE.read_bytes(), before)

    def test_render_cli_rejects_invalid_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/"bad.json"
            out = Path(tmp)/"bad.md"
            for payload in (b"{", b"[]", b" " * (8*1024*1024+1)):
                source.write_bytes(payload)
                run = subprocess.run([sys.executable,"-m","faultline","render",str(source),"--output",str(out)],capture_output=True)
                self.assertEqual(run.returncode, 2)
                self.assertFalse(out.exists())

    def test_explicit_run_keeps_strict_exit_code(self):
        cmd = [sys.executable, "-m", "faultline", "run", "--policy", "blind-retry", "--fault", "lost-ack", "--transport", "http", "--strict"]
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 1)
        cmd[5] = "keyed-retry"
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)

if __name__ == "__main__":
    unittest.main()
