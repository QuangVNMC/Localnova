#!/usr/bin/env python3
"""Logging HTTP server for reverse engineering the Strinova client.

Logs method, path, headers, and raw body (hex + ascii) to stdout and a log file.
"""
import http.server
import socketserver
import sys
import os
import datetime
import binascii

LOG = os.environ.get("LOGSERVER_LOG", "/tmp/gw.log")


def log(msg):
    line = msg if isinstance(msg, str) else repr(msg)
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
            log("  %s: %s" % (k, v))
        if body:
            log("BODY len=%d" % len(body))
            log("  hex: %s" % binascii.hexlify(body).decode())
            log("  txt: %r" % body)
        # default: 404
        resp = b""
        self.send_response(404)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    os.makedirs(os.path.dirname(LOG) or ".", exist_ok=True)
    with socketserver.ThreadingTCPServer(("0.0.0.0", port), Handler) as httpd:
        log("listening on 0.0.0.0:%d -> %s" % (port, LOG))
        httpd.serve_forever()
