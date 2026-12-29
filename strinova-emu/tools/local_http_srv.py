#!/usr/bin/env python3
"""Local HTTP endpoint server for offline Strinova (port 8086).

Serves:
  * announcement/showContext -> empty successful response (boot gate)
  * puffer_res.eifs          -> local file if present (arg 3)
  * connectivity checks      -> 204
  * anything else            -> generic successful JSON (logged)
"""
import http.server
import socketserver
import sys
import time
import socket

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8086
LOG = sys.argv[2] if len(sys.argv) > 2 else '/data/data/com.termux/files/home/strinova/http.log'
EIFS = sys.argv[3] if len(sys.argv) > 3 else ''

ANN_BODY = (b'{"code":0,"desc":"......","result":{"encrypt":"NONE","data":[]},'
            b'"traceId":"local0000000000000000000000000"}')
GENERIC_BODY = (b'{"code":0,"desc":"ok","result":{"encrypt":"NONE","data":[]},'
                b'"traceId":"local0000000000000000000000000"}')


def log(msg):
    try:
        with open(LOG, 'a', buffering=1) as f:
            f.write('%s %s\n' % (time.strftime('%H:%M:%S'), msg))
    except Exception:
        pass


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def _path(self):
        return self.path.split('?', 1)[0]

    def _send(self, code, body=b'', ctype='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _handle(self):
        length = int(self.headers.get('Content-Length') or 0)
        req_body = self.rfile.read(length) if length else b''
        path = self._path()
        log('%s %s %s headers=%s body=%r' %
            (self.command, self.path, self.client_address, dict(self.headers),
             req_body[:1000]))
        if path.endswith('/generate_204') or path.endswith('/gen_204'):
            self._send(204)
        elif 'announcement/showContext' in path:
            self._send(200, ANN_BODY)
        elif path.endswith('/puffer_res.eifs') and EIFS:
            try:
                data = open(EIFS, 'rb').read()
                self._send(200, data, 'application/octet-stream')
            except Exception as exc:
                log('eifs read error %r' % (exc,))
                self._send(404, b'{}')
        else:
            self._send(200, GENERIC_BODY)

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle

    def log_message(self, fmt, *args):
        pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    address_family = socket.AF_INET6

    def server_bind(self):
        try:
            self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        except Exception:
            pass
        super().server_bind()


def main():
    log('local_http_srv up %d' % PORT)
    httpd = Server(('::', PORT), Handler)
    httpd.serve_forever()


if __name__ == '__main__':
    main()
