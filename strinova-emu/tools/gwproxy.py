#!/usr/bin/env python3
"""Transparent HTTP logging proxy for the Strinova Dolphin/Puffer update checks.

Listens on 0.0.0.0:8080 and forwards requests to a configurable upstream host,
logging the full request and response. Used to learn the Dolphin update protocol.

Usage: gwproxy.py [listen_port] [upstream_host] [logfile]
"""
import http.client
import http.server
import socketserver
import sys
import os
import datetime
import binascii
import json

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
UPSTREAM = sys.argv[2] if len(sys.argv) > 2 else "download.26894530-1-1.dmpplat.com"
LOG = sys.argv[3] if len(sys.argv) > 3 else "/tmp/gw.log"
UPSTREAM_PORT = int(os.environ.get("UPSTREAM_PORT", "80"))


def log(msg):
    line = str(msg)
    with open(LOG, "a") as f:
        f.write(line + "\n")
    print(line, flush=True)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        log("=" * 70)
        log("%s %s %s" % (datetime.datetime.now().isoformat(), self.command, self.path))
        log("client: %s" % (self.client_address,))
        for k, v in self.headers.items():
            log("  > %s: %s" % (k, v))
        if body:
            log("BODY len=%d" % len(body))
            log("  hex: %s" % binascii.hexlify(body).decode())
            try:
                log("  txt: %s" % body.decode("utf-8", "replace"))
            except Exception:
                pass

        # Forward to upstream
        skip = {"host", "connection", "proxy-connection", "accept-encoding", "content-length"}
        hdrs = {k: v for k, v in self.headers.items() if k.lower() not in skip}
        hdrs["Host"] = UPSTREAM
        if body:
            hdrs["Content-Length"] = str(len(body))
        status = 502
        data = b""
        out_headers = []
        try:
            conn = http.client.HTTPConnection(UPSTREAM, UPSTREAM_PORT, timeout=25)
            conn.request(self.command, self.path, body=body if body else None, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            status = resp.status
            out_headers = resp.getheaders()
            log("<<< %d %s len=%d" % (resp.status, resp.reason, len(data)))
            for k, v in out_headers:
                log("  < %s: %s" % (k, v))
            try:
                log("  resp txt: %s" % data.decode("utf-8", "replace"))
            except Exception:
                pass
            conn.close()
        except Exception as e:
            log("!!! upstream error: %r" % (e,))
            data = json.dumps({"code": 0, "msg": "ok"}).encode()
            out_headers = [("Content-Type", "application/json")]
            status = 200

        self.send_response(status)
        sent_len = False
        for k, v in out_headers:
            lk = k.lower()
            if lk in ("transfer-encoding", "connection", "content-length"):
                continue
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    os.makedirs(os.path.dirname(LOG) or ".", exist_ok=True)
    with socketserver.ThreadingTCPServer(("0.0.0.0", PORT), Handler) as httpd:
        log("listening on 0.0.0.0:%d -> %s:%d -> %s" % (PORT, UPSTREAM, UPSTREAM_PORT, LOG))
        httpd.serve_forever()
