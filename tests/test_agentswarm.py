import json
import threading
import unittest
from http.client import HTTPConnection
from faultline.adapters.agentswarm import Provider, scenario_events, classify, TEXT, UNICODE_TEXT

def response(summary, completed, text=TEXT):
    return {"result":{"content":[{"type":"text","text":summary}],
                      "structuredContent":{"assistantText":text,"stream":{"completed":completed}}}}

class AgentSwarmProbeTests(unittest.TestCase):
    def classify(self, case, result):
        provider=Provider(case)
        provider.events_sent=scenario_events(case)
        return classify(result,provider)

    def test_partial_is_not_terminal(self):
        r=self.classify("partial-eof",response("OpenCode delegate `worker` completed with 27 assistant char(s).",False))
        self.assertTrue(r["violation"])
        self.assertFalse(r["observed_terminal"])
        self.assertEqual(r["outcome"],"inconsistent")

    def test_other_session_terminal_is_not_target_terminal(self):
        r=self.classify("other-session-idle",response("OpenCode delegate `worker` completed.",False))
        self.assertTrue(r["violation"])

    def test_matching_terminal_control(self):
        r=self.classify("complete",response("OpenCode delegate `worker` completed.",True))
        self.assertEqual(r["outcome"],"acknowledged")
        self.assertFalse(r["violation"])

    def test_negative_summary_not_misclassified(self):
        r=self.classify("partial-eof",response("OpenCode delegate `worker` not completed.",False))
        self.assertFalse(r["violation"])

    def test_structured_false_success_not_missed(self):
        r=self.classify("empty-eof",response("Unknown",True,None))
        self.assertTrue(r["violation"])

    def test_rpc_error_is_not_completion(self):
        r=self.classify("empty-eof",{"error":{"code":-32000}})
        self.assertEqual(r["outcome"],"rpc-error")

    def test_valid_unicode_corruption_detected(self):
        r=self.classify("unicode-split-chunk",response("OpenCode delegate `worker` completed.",True,"Ghana ?"))
        self.assertIn("terminal_text_not_preserved",r["findings"])
    def test_valid_unicode_rejection_detected(self):
        r=self.classify("unicode-split-chunk",{"error":{"code":-32000}})
        self.assertIn("valid_terminal_stream_rejected",r["findings"])
    def test_fixture_real_tcp_order(self):
        self.check_fixture("partial-eof")

    def test_unicode_chunk_transfer_reassembles_valid_utf8(self):
        self.check_fixture("unicode-complete")
        self.check_fixture("unicode-split-chunk")

    def check_fixture(self, scenario):
        provider=Provider(scenario)
        with provider.serve() as port:
            def request(method,path,payload=None):
                c=HTTPConnection("127.0.0.1",port,timeout=5)
                c.request(method,path,json.dumps(payload) if payload else None,
                          {"Content-Type":"application/json"} if payload else {})
                r=c.getresponse(); body=r.read(); status=r.status; c.close()
                return status,body
            self.assertEqual(request("GET","/global/health")[0],200)
            for parent in (None,"ses_team"):
                self.assertEqual(request("POST","/session",{"parentID":parent})[0],200)
            # Open event stream before the prompt to model the real client's order.
            stream=HTTPConnection("127.0.0.1",port,timeout=5)
            stream.request("GET","/event")
            r=stream.getresponse()
            self.assertEqual(r.status,200)
            self.assertEqual(request("POST","/session/ses_worker/prompt_async",
                {"parts":[{"type":"text","text":"Faultline synthetic probe"}]})[0],204)
            frames=[json.loads(x[6:]) for x in r.read().decode().splitlines() if x.startswith("data: ")]
            stream.close()
        # The client can read the completed HTTP chunk before the handler
        # records its send trace. The server context joins handlers first.
        self.assertEqual(frames,scenario_events(scenario))
        self.assertEqual(provider.prompts,1)
        self.assertEqual(provider.events_sent,frames)
        self.assertEqual(provider.protocol_errors,[])

if __name__=="__main__": unittest.main()
