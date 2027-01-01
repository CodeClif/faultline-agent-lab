"""Render existing evidence without executing an agent or loading external resources."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 1000
REFERENCE = "faultline.report/v1"
SDK = "faultline.openai-agents-checkpoint/v1"
SWARM = "faultline.agentswarm-probe/v1"
EXPLANATIONS = {
    "duplicate_effect": "The same synthetic action produced more than one durable effect.",
    "false_success": "The controller reported success without exactly one durable effect.",
    "unverified_success": "The controller reported success without a validated acknowledgement.",
    "acknowledged_without_valid_receipt": "A resumed worker claimed acknowledgement without a matching receipt.",
    "effect_without_approval": "A synthetic effect occurred without approval.",
    "effect_before_approval": "The external provider received a call or committed an effect before approval.",
    "reported_success_without_exactly_one_effect": "A resumed worker reported success but the independent ledger did not contain exactly one effect.",
    "success_without_approval": "A resumed worker reported success without approval.",
    "unexpected_dispatch_before_crash": "The provider received a call even though the worker was supposed to crash before dispatch.",
    "effect_before_resume": "The external action occurred before checkpoint resume.",
    "completion_without_target_terminal": "The runtime reported completion without a terminal event for the target session.",
    "terminal_stream_not_recognized": "A matching terminal event was emitted but not recognised.",
    "terminal_text_not_preserved": "The acknowledged terminal text did not match the fixture.",
    "valid_terminal_stream_rejected": "The runtime rejected a valid stream with a matching terminal event.",
}

def field(row, key, kind=str):
    value = row.get(key)
    if type(value) is not kind:
        raise ValueError(f"invalid or missing {key}")
    return value

def safe(value):
    """Escape Markdown and HTML, including untrusted report table cells."""
    value = str(value)
    value = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", value)
    return "".join(f"&#{ord(c)};" if c in r'\`*_{}[]()<>#!|&' else c for c in value)

def findings(row, key):
    values = field(row, key, list)
    if any(type(v) is not str or not v or len(v) > 120 for v in values):
        raise ValueError("invalid finding identifier")
    return values

def normalize(data):
    if not isinstance(data, dict):
        raise ValueError("report must be a JSON object")
    schema = field(data, "schema")
    if schema not in (REFERENCE, SDK, SWARM):
        raise ValueError("unknown report schema")
    scope = field(data, "scope")
    rows = field(data, "results", list)
    if not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError("empty or oversized result matrix")
    cases, identities = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("result rows must be objects")
        if schema == SWARM:
            identity = (field(row, "scenario"),)
            flags = findings(row, "findings")
            violation = field(row, "violation", bool)
            outcome = field(row, "outcome")
            if outcome not in ("acknowledged", "inconsistent", "not-confirmed", "rpc-error") or bool(flags) != violation:
                raise ValueError("inconsistent AgentSwarm result")
            terminal = field(row, "observed_terminal", bool)
            reported = field(row, "reported_complete", bool)
            if not violation and (reported and not terminal or terminal and outcome != "acknowledged"):
                raise ValueError("inconsistent AgentSwarm completion evidence")
            status = "finding" if violation else "verified" if outcome == "acknowledged" and terminal and reported else "not-confirmed"
            observation = f"Terminal observed: {terminal}; completion reported: {reported}; outcome: {outcome}"
        else:
            identity = ((field(row, "transport"), field(row, "policy"), field(row, "fault"))
                        if schema == REFERENCE else (field(row, "provider_mode"), field(row, "scenario")))
            flags = findings(row, "violations")
            status = field(row, "result")
            effects = field(row, "durable_effects", int)
            if effects < 0 or status not in ("verified", "unresolved", "unsafe") or bool(flags) != (status == "unsafe") or (effects > 1 and status != "unsafe"):
                raise ValueError("inconsistent effect result")
            if schema == REFERENCE:
                controller = field(row, "controller")
                if status == "verified" and (effects != 1 or controller != "succeeded"):
                    raise ValueError("inconsistent verified reference result")
                observation = f"Durable effects: {effects}; controller: {controller}; dispatches: {field(row, 'dispatches', int)}"
            else:
                calls = field(row, "provider_calls", list)
                expected_effects = 0 if identity[1] in ("pending", "rejected") else 1
                if status == "verified" and (effects != expected_effects or (expected_effects == 0 and calls)):
                    raise ValueError("inconsistent verified SDK result")
                observation = f"Durable effects: {effects}; provider calls: {len(calls)}"
        if identity in identities:
            raise ValueError("duplicate scenario identity")
        identities.add(identity)
        cases.append((identity, status, observation, flags))
    totals = Counter(case[1] for case in cases)
    counts = ("verified", "not-confirmed", "finding") if schema == SWARM else ("verified", "unresolved", "unsafe")
    summary = {key: totals[key] for key in counts}
    if schema != SWARM:
        declared = field(data, "summary", dict)
        if set(declared) != set(summary) or any(type(v) is not int for v in declared.values()) or declared != summary:
            raise ValueError("reported summary disagrees with result rows")
    return schema, scope, cases, summary

def render(data, digest):
    schema, scope, cases, totals = normalize(data)
    lines = ["# Faultline evidence report", "", f"**Scope:** {safe(scope)}",
             f"**Schema:** `{schema}`", f"**Source JSON SHA-256:** `{digest}`", ""]
    if schema == SWARM:
        for key in ("source_revision_declared", "binary_sha256"):
            value = field(data, key)
            if not re.fullmatch(r"[a-f0-9]{40}" if key.startswith("source") else r"[a-f0-9]{64}", value):
                raise ValueError("invalid AgentSwarm provenance")
            lines.append(f"**{key.replace('_', ' ')}:** `{value}`")
    elif schema == SDK:
        lines.append(f"**SDK version:** {safe(field(data, 'sdk_version'))}")
    lines.extend(["", "## Summary", "", "| Outcome | Cases |", "| --- | ---: |"])
    lines.extend(f"| {status} | {count} |" for status, count in totals.items())
    lines += ["", "Verified means the specific fixture met its evidence contract. An unresolved or not-confirmed result is not successful execution. A finding is a scoped protocol observation, not a blanket security claim.", "",
              "Deliberate negative controls are included in the reference and SDK matrices. These counts do not measure live AI safety or production readiness. This renderer validates report structure and counts; it does not authenticate the source or rerun the experiment.", "",
              "## Cases", "", "| Scenario | Result | Observation | Finding identifiers |", "| --- | --- | --- | --- |"]
    for identity, status, obs, flags in cases:
        lines.append(f"| {' / '.join(map(safe, identity))} | {status} | {safe(obs)} | {', '.join(map(safe, flags)) or 'None recorded'} |")
    lines += ["", "## Findings explained", ""]
    seen = sorted({v for case in cases for v in case[3]})
    if not seen:
        lines.append("No finding identifiers in this selection; the scope and unresolved results still matter.")
    for flag in seen:
        lines.append(f"- **{safe(flag)}:** {EXPLANATIONS.get(flag, 'See the original JSON and adapter contract for this observation.')}")
    return "\n".join(lines) + "\n"

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report", type=Path)
    p.add_argument("--output", type=Path, help="write Markdown to a new file; otherwise print")
    a = p.parse_args(argv)
    try:
        with a.report.open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("report exceeds 8 MiB")
        body = render(json.loads(raw), hashlib.sha256(raw).hexdigest())
        if a.output:
            with a.output.open("x", encoding="utf-8", newline="\n") as f:
                f.write(body)
        else:
            # ASCII-safe fallback for narrow Windows terminal encodings.
            enc = sys.stdout.encoding or "utf-8"
            print(body.encode(enc, errors="backslashreplace").decode(enc), end="")
    except (OSError, ValueError, UnicodeError) as exc:
        p.error(str(exc))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
