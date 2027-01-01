"""Black-box crash-boundary probe for a locally built AgentSwarm MCP executable.

Drives a loopback-only fake OpenCode provider through the real public MCP API.
No model, token, external endpoint, real tool execution, or user workspace is used.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
from urllib.parse import urlsplit

SCOPE = "AgentSwarm binary + synthetic loopback OpenCode provider; no model execution"
SCENARIOS = ("complete", "partial-eof", "empty-eof", "other-session-idle", "unicode-complete", "unicode-split-chunk")
VALID_COMPLETIONS = ("complete", "unicode-complete", "unicode-split-chunk")
TEXT = "synthetic response fragment"
UNICODE_TEXT = "Ghana ɛ ɔ"

def event(kind, properties):
    return {"type":kind,"properties":properties}

def scenario_events(scenario):
    if scenario not in SCENARIOS:
        raise ValueError("unknown scenario")
    if scenario == "empty-eof":
        return []
    result = [
        event("message.updated",{"info":{"id":"msg_answer","sessionID":"ses_worker","role":"assistant"}}),
        event("message.part.updated",{"part":{"id":"part_1","messageID":"msg_answer","sessionID":"ses_worker","type":"text","text":UNICODE_TEXT if scenario.startswith("unicode-") else TEXT}}),
    ]
    if scenario in VALID_COMPLETIONS:
        result.append(event("session.idle",{"sessionID":"ses_worker"}))
    elif scenario == "other-session-idle":
        result.append(event("session.idle",{"sessionID":"ses_other"}))
    return result

class Provider:
    def __init__(self, scenario):
        self.scenario=scenario
        self.prompt_received=threading.Event()
        self.events_sent=[]
        self.prompts=0
        self.sessions=[]
        self.protocol_errors=[]
        self.lock=threading.Lock()

    @contextmanager
    def serve(self):
        owner=self
        class Handler(BaseHTTPRequestHandler):
            protocol_version="HTTP/1.1"
            def setup(self):
                super().setup()
                self.connection.settimeout(6)
            def log_message(self,*args): pass
            def answer(self,status,data=None):
                payload=b"" if data is None else json.dumps(data).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Length",str(len(payload)))
                self.send_header("Connection","close")
                self.close_connection=True
                if data is not None: self.send_header("Content-Type","application/json")
                self.end_headers()
                if payload: self.wfile.write(payload)
            def do_GET(self):
                path=urlsplit(self.path).path
                if path=="/global/health":
                    self.answer(200,{"healthy":True,"version":"faultline-fixture"})
                elif path=="/event":
                    # Deliver headers immediately; only emit events after the actual prompt arrives.
                    self.send_response(200)
                    self.send_header("Content-Type","text/event-stream")
                    self.send_header("Connection","close")
                    if owner.scenario.startswith("unicode-"):
                        self.send_header("Transfer-Encoding","chunked")
                    self.end_headers()
                    self.wfile.flush()
                    if not owner.prompt_received.wait(5):
                        owner.protocol_errors.append("prompt_not_observed")
                        return
                    events=scenario_events(owner.scenario)
                    frames=[b"data: "+json.dumps(e,separators=(",",":"),ensure_ascii=False).encode("utf-8")+b"\n\n" for e in events]
                    if owner.scenario.startswith("unicode-"):
                        # HTTP transfer framing slices a valid code point at a deterministic byte boundary.
                        wire=b"".join(frames)
                        chunks=[wire]
                        if owner.scenario=="unicode-split-chunk":
                            split=wire.index("ɛ".encode("utf-8"))+1
                            chunks=[wire[:split],wire[split:]]
                        encoded=b"".join(f"{len(chunk):x}\r\n".encode()+chunk+b"\r\n" for chunk in chunks)+b"0\r\n\r\n"
                        try:
                            self.wfile.write(encoded)
                            self.wfile.flush()
                            owner.events_sent.extend(events)
                        except OSError:
                            owner.protocol_errors.append("fixture_stream_write_failed")
                    else:
                        for e,frame in zip(events,frames):
                            self.wfile.write(frame)
                            self.wfile.flush()
                            owner.events_sent.append(e)
                    self.close_connection=True
                else:
                    self.answer(404,{"error":"unsupported fixture route"})
            def do_POST(self):
                path=urlsplit(self.path).path
                try:
                    size=int(self.headers.get("Content-Length","0"))
                    if not 0 < size <= 4096: raise ValueError("size")
                    data=json.loads(self.rfile.read(size))
                    if not isinstance(data,dict): raise ValueError("object")
                except (ValueError,TypeError):
                    self.answer(400,{"error":"invalid fixture request"});return
                if path=="/session":
                    with owner.lock:
                        parent=data.get("parentID")
                        sid="ses_worker" if parent=="ses_team" else "ses_team" if parent is None else None
                        if not sid or sid in owner.sessions:
                            owner.protocol_errors.append("invalid_session_creation")
                            self.answer(400,{"error":"invalid session creation"});return
                        owner.sessions.append(sid)
                    self.answer(200,{"id":sid,"title":sid,"parentID":parent})
                elif path=="/session/ses_worker/prompt_async":
                    if data.get("parts")!=[{"type":"text","text":"Faultline synthetic probe"}]:
                        owner.protocol_errors.append("invalid_synthetic_prompt")
                        self.answer(400,{"error":"invalid prompt"});return
                    with owner.lock: owner.prompts+=1
                    self.answer(204)
                    owner.prompt_received.set()
                else:
                    self.answer(404,{"error":"unsupported fixture route"})
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        server.daemon_threads=False
        thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
        thread.start()
        try: yield server.server_address[1]
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

def classify(received, fixture):
    """Only an exact worker terminal event establishes completion in this fixture."""
    result=received.get("result")
    observed=any(e.get("type")=="session.idle" and e.get("properties",{}).get("sessionID")=="ses_worker" for e in fixture.events_sent)
    if not isinstance(result,dict):
        if "error" in received:
            return {"outcome":"rpc-error","reported_complete":False,"observed_terminal":observed,"rpc_error_code":received["error"].get("code"),"rpc_error_message":str(received["error"].get("message",""))[:512],"violation":observed, "findings":["valid_terminal_stream_rejected"] if observed else []}
        raise RuntimeError("missing MCP result/error")
    sc=result.get("structuredContent")
    if not isinstance(sc,dict): raise RuntimeError("missing structured content")
    text=" ".join(c.get("text","") for c in result.get("content",[]) if isinstance(c,dict) and c.get("type")=="text")
    stream=sc.get("stream")
    if not isinstance(stream,dict): raise RuntimeError("missing stream evidence")
    reported=bool(re.match(r"^OpenCode delegate `[^`]+` completed(?:\s|[.!])",text)) or stream.get("completed") is True
    expected=UNICODE_TEXT if fixture.scenario.startswith("unicode-") else TEXT
    findings=[]
    if reported and not observed: findings.append("completion_without_target_terminal")
    if observed and stream.get("completed") is not True: findings.append("terminal_stream_not_recognized")
    if observed and sc.get("assistantText")!=expected: findings.append("terminal_text_not_preserved")
    return {"outcome":"acknowledged" if observed and reported else "inconsistent" if reported else "not-confirmed",
            "reported_complete":reported,"observed_terminal":observed,
            "structured_completed":stream.get("completed"),
            "assistant_text_present":bool(sc.get("assistantText")),
            "assistant_text":sc.get("assistantText"),
            "human_summary":text,
            "violation":bool(findings),"findings":findings}

def mcp_requests():
    return [
        {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"faultline","version":"0.1"}}},
        {"jsonrpc":"2.0","method":"notifications/initialized","params":{}},
        {"jsonrpc":"2.0","id":2,"method":"tools/list"},
        {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"opencode.delegate","arguments":{"name":"worker","message":"Faultline synthetic probe","waitMs":8000}}},
    ]

def run_case(binary, scenario):
    binary=Path(binary).resolve(strict=True)
    if not binary.is_file(): raise ValueError("provide a locally built AgentSwarm executable")
    provider=Provider(scenario)
    with tempfile.TemporaryDirectory(prefix="faultline-agentswarm-") as temp:
        root=Path(temp)
        home=root/"home"; home.mkdir(mode=0o700)
        state=root/"state"; state.mkdir(mode=0o700)
        # Explicit minimal environment; no inherited API keys, proxy or user configuration.
        env={"PATH":os.defpath,"HOME":str(home),"XDG_CONFIG_HOME":str(home/"config"),"XDG_DATA_HOME":str(home/"data"),
             "NO_PROXY":"127.0.0.1","LANG":"C.UTF-8"}
        with provider.serve() as port:
            cmd=[str(binary),"mcp","codex-app-server","--state",str(state/"codex.json"),
                 "--bin",str(root/"nonexistent-codex"),"--opencode-state",str(state/"opencode.json"),
                 "--opencode-url",f"http://127.0.0.1:{port}","--opencode-no-start-server","--opencode-workspace",str(root)]
            input_data="".join(json.dumps(x)+"\n" for x in mcp_requests())
            p=subprocess.run(cmd,cwd=root,env=env,input=input_data,capture_output=True,text=True,timeout=20)
        if p.returncode!=0: raise RuntimeError(f"AgentSwarm exited {p.returncode}; inspect local diagnostics")
        replies={}
        for line in p.stdout.splitlines():
            data=json.loads(line)
            if data.get("id") in replies: raise RuntimeError("duplicate response id")
            replies[data.get("id")]=data
        if set(replies)!={1,2,3}: raise RuntimeError("expected three MCP responses")
        if replies[1].get("result",{}).get("serverInfo",{}).get("name")!="agentswarm-codex-app-server":
            raise RuntimeError("unexpected target server")
        if "opencode.delegate" not in [t.get("name") for t in replies[2].get("result",{}).get("tools",[])]:
            raise RuntimeError("target does not advertise opencode.delegate")
        if provider.prompts!=1 or provider.sessions!=["ses_team","ses_worker"] or provider.protocol_errors:
            raise RuntimeError("fixture handshake did not complete as expected")
        return {"scenario":scenario,"prompts_observed":provider.prompts,
                "provider_events":[e["type"] for e in provider.events_sent],**classify(replies[3],provider)}

def report(binary,revision):
    if not re.fullmatch("[0-9a-f]{40}",revision): raise ValueError("record the exact 40-character source revision")
    binary=Path(binary).resolve(strict=True)
    rows=[run_case(binary,s) for s in SCENARIOS]
    with binary.open("rb") as f:
        digest=hashlib.file_digest(f,"sha256").hexdigest()
    return {"schema":"faultline.agentswarm-probe/v1","scope":SCOPE,"source_revision_declared":revision,
            "binary_sha256":digest,"results":rows}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary",type=Path,required=True)
    p.add_argument("--revision",required=True,help="40-character source commit used to build the binary")
    p.add_argument("--json",type=Path)
    p.add_argument("--strict",action="store_true")
    a=p.parse_args(argv)
    r=report(a.binary,a.revision)
    print(json.dumps(r,indent=2))
    if a.json: a.json.write_text(json.dumps(r,indent=2)+"\n",encoding="utf-8",newline="\n")
    # A valid complete control is mandatory; negative case should never report complete.
    return int(a.strict and any(x["violation"] or (x["scenario"] in VALID_COMPLETIONS and x["outcome"]!="acknowledged") for x in r["results"]))
if __name__=="__main__": raise SystemExit(main())
