import http.server, socketserver, time, sys

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8086
LOG = sys.argv[2] if len(sys.argv) > 2 else '/data/data/com.termux/files/home/strinova/http.log'
BODY = open(sys.argv[3], 'rb').read() if len(sys.argv) > 3 else b'{"predownload":"false","full":{"versionInterval":5},"AllChannelsFull":{"size":0}}'

class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, fmt, *args):
        open(LOG, 'a', buffering=1).write('%s %s %s\n' % (time.strftime('%H:%M:%S'), self.address_string(), fmt % args))
    def do_GET(self):
        open(LOG, 'a', buffering=1).write('%s GET %s from %s headers=%s\n' % (time.strftime('%H:%M:%S'), self.path, self.address_string(), dict(self.headers)))
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(BODY)))
        self.end_headers()
        self.wfile.write(BODY)
    do_POST = do_GET

socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.ThreadingTCPServer(('0.0.0.0', PORT), H)
open(LOG, 'a', buffering=1).write('%s http_srv up %d\n' % (time.strftime('%H:%M:%S'), PORT))
httpd.serve_forever()
