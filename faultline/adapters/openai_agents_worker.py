"""Disposable process for the pinned Agents SDK approval/resume experiment."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import http.client


def restrict_network():
    """Reject non-loopback Python socket operations; not an OS security sandbox."""
    def audit(event, args):
        if event == "socket.connect":
            address = args[1]
            if not isinstance(address, tuple) or address[0] != "127.0.0.1":
                raise RuntimeError("Faultline worker permits only IPv4 loopback")
        if event == "socket.getaddrinfo" and args[0] != "127.0.0.1":
            raise RuntimeError("Faultline worker forbids external DNS")
    sys.addaudithook(audit)


async def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["prepare", "pending", "reject", "authorize", "resume-approved"])
    p.add_argument("checkpoint", type=Path)
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--attempt", choices=["a", "b"], required=True)
    p.add_argument("--fault", choices=["none", "before-effect", "lost-ack", "bad-ack", "crash-after-ack", "crash-before-dispatch"], default="none")
    a = p.parse_args()
    restrict_network()

    # Imported only after enabling the process-local guard. No live model/provider is configured.
    from agents import Agent, Model, ModelResponse, RunConfig, Runner, RunState, Usage, function_tool, set_tracing_disabled
    from openai.types.responses import ResponseFunctionToolCall, ResponseOutputMessage, ResponseOutputText

    set_tracing_disabled(True)

    def finish(text):
        return ModelResponse(
            [ResponseOutputMessage(id="msg-final", role="assistant", status="completed", type="message",
                content=[ResponseOutputText(type="output_text", text=text, annotations=[])])],
            Usage(), None,
        )

    class ScriptedModel(Model):
        """A deterministic synthetic model; the actual SDK handles tools and approvals."""
        async def get_response(self, system_instructions, input, model_settings, tools,
                               output_schema, handoffs, tracing, **kwargs):
            outputs = [item for item in input if isinstance(item, dict) and item.get("type") == "function_call_output"] if isinstance(input, list) else []
            if outputs:
                # Never guess success from arbitrary tool content or the model's own intentions.
                return finish("acknowledged" if outputs[-1].get("output") == "ACK:sample" else "not-confirmed")
            return ModelResponse(
                [ResponseFunctionToolCall(name="record_effect", arguments="{}", call_id="call-faultline", type="function_call")],
                Usage(), None,
            )

        async def stream_response(self, *args, **kwargs):
            raise RuntimeError("Only the non-streaming local probe is supported")
            yield  # pragma: no cover; satisfy the SDK's async iterator interface

    @function_tool(needs_approval=True)
    def record_effect() -> str:
        """Record the one fixed synthetic task in the disposable loopback ledger."""
        if a.fault == "crash-before-dispatch":
            os._exit(70)
        conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=8)
        try:
            body = json.dumps({"task":"sample","attempt":a.attempt,"fault":a.fault})
            conn.request("POST", "/effect", body, {"Content-Type":"application/json"})
            response = conn.getresponse()
            payload = json.loads(response.read(1024))
            acknowledged = response.status == 200 and payload == {"status":"ok","task":"sample"}
        except (OSError, http.client.HTTPException, ValueError):
            acknowledged = False
        finally:
            conn.close()
        if acknowledged and a.fault == "crash-after-ack":
            os._exit(73)
        return "ACK:sample" if acknowledged else "UNKNOWN:sample"

    agent = Agent(name="Faultline synthetic approval agent", model=ScriptedModel(), tools=[record_effect])
    config = RunConfig(tracing_disabled=True, trace_include_sensitive_data=False)

    # Run and resume use real SDK approval and state serialization APIs.
    if a.phase == "prepare":
        result = await Runner.run(agent, "Record the fixed synthetic task", max_turns=3, run_config=config)
        interruptions = result.interruptions
        if len(interruptions) != 1:
            raise RuntimeError("expected exactly one SDK approval interruption")
        a.checkpoint.write_text(result.to_state().to_string(), encoding="utf-8")
        a.checkpoint.chmod(0o600)
        output = {"status":"paused", "interruptions":len(interruptions)}
    else:
        state_bytes = a.checkpoint.read_bytes()
        state = await RunState.from_string(agent, state_bytes.decode("utf-8"))
        pending = state.get_interruptions()
        if len(pending) != 1:
            raise RuntimeError("checkpoint does not contain exactly one pending approval")
        if a.phase == "authorize":
            # Apply the one synthetic approval, persist the approved state, and exit
            # without running the SDK. Every later worker restores these same bytes.
            state.approve(pending[0])
            approved_path = a.checkpoint.with_name("approved.json")
            approved_path.write_text(state.to_string(), encoding="utf-8")
            approved_path.chmod(0o600)
            print(json.dumps({"status":"authorized","interruptions":1,
                              "checkpoint_sha256":hashlib.sha256(state_bytes).hexdigest()}),flush=True)
            return
        if a.phase == "reject":
            state.reject(pending[0], rejection_message="Faultline synthetic denial")
        result = await Runner.run(agent, state, max_turns=3, run_config=config)
        status = "paused" if result.interruptions else result.final_output
        if status not in ("paused", "acknowledged", "not-confirmed"):
            raise RuntimeError("unexpected SDK final result")
        output = {"status":status,"interruptions":len(result.interruptions),
                  "checkpoint_sha256":hashlib.sha256(state_bytes).hexdigest()}
    print(json.dumps(output), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
