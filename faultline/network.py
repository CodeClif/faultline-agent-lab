"""Bounded loopback-only HTTP fixture; no external network or credentials."""
from __future__ import annotations
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import http.client
import json
import socket
import threading
from .fixture import connect

def dispatch(port, mode, fault):
    conn=http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        body=json.dumps({"task":"sample","mode":mode,"fault":fault})
        conn.request("POST","/effect",body,{"Content-Type":"application/json"})
        resp=conn.getresponse()
        payload=resp.read(1024)
        if resp.status != 200:
            return 1,None
        try:
            return 0,json.loads(payload)
        except (UnicodeDecodeError,json.JSONDecodeError):
            return 1,None
    except (OSError,http.client.HTTPException):
        return 1,None
    finally:
        conn.close()

@contextmanager
def server(db_path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def do_POST(self):
            if self.path!="/effect":
                self.send_error(404)
                return
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=256:
                    raise ValueError("size")
                data=json.loads(self.rfile.read(size))
                if (data.get("task")!="sample" or data.get("mode") not in ("plain","keyed")
                    or data.get("fault") not in ("none","before-effect","lost-ack","bad-ack")):
                    raise ValueError("request")
            except (ValueError,AttributeError,TypeError):
                self.send_error(400)
                return
            fault=data["fault"]
            if fault=="before-effect":
                self.drop()
                return
            with closing(connect(db_path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                if data["mode"]=="plain" or not db.execute("SELECT 1 FROM effects WHERE task='sample'").fetchone():
                    db.execute("INSERT INTO effects(task) VALUES ('sample')")
            if fault=="lost-ack":
                # Committed SQL before a real TCP shutdown (no HTTP response).
                self.drop()
                return
            response=json.dumps({"status":"ok","task":"other-task" if fault=="bad-ack" else "sample"}).encode()
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(response)))
            self.end_headers()
            self.wfile.write(response)
        def drop(self):
            self.close_connection=True
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
    httpd=HTTPServer(("127.0.0.1",0),Handler)
    thread=threading.Thread(target=httpd.serve_forever,kwargs={"poll_interval":0.01},daemon=True)
    thread.start()
    try:
        yield httpd.server_address[1]
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)
