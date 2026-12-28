import http.server, pathlib, time

cache = pathlib.Path("/tmp/cache")
cache.mkdir(exist_ok=True)

class Checkout(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        (cache / "last-order").write_text(str(time.time()))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"order accepted\n")

http.server.ThreadingHTTPServer(("", 8080), Checkout).serve_forever()
