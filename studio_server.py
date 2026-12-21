"""Serve Forge Intelligence Studio on loopback only. No deployment or external requests by default."""
from __future__ import annotations
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from studio_core import Studio

ROOT = Path(__file__).resolve().parent
STATIC = {"/":("studio.html","text/html; charset=utf-8"),
          "/studio.css":("studio.css","text/css; charset=utf-8"),
          "/studio-app.mjs":("studio-app.mjs","text/javascript; charset=utf-8"),
          "/atlas-ui.mjs":("atlas-ui.mjs","text/javascript; charset=utf-8"),
          "/cortex-ui.mjs":("cortex-ui.mjs","text/javascript; charset=utf-8"),
          "/cortex-graph.mjs":("cortex-graph.mjs","text/javascript; charset=utf-8"),
          "/nexus-ui.mjs":("nexus-ui.mjs","text/javascript; charset=utf-8"),
          "/workflow-graph.mjs":("workflow-graph.mjs","text/javascript; charset=utf-8"),
          "/neural-ui.mjs":("neural-ui.mjs","text/javascript; charset=utf-8"),
          "/studio-components.mjs":("studio-components.mjs","text/javascript; charset=utf-8"),
          "/forge-security.mjs":("forge-security.mjs","text/javascript; charset=utf-8")}
MAX_BODY = 64_000


def make_server(port=8765, database=ROOT / ".forge-studio.sqlite", allow_ollama=False):
    studio = Studio(database, allow_ollama)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            # Do not log questions, filenames, document bodies or query strings.
            pass

        def send_data(self, status, content, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(content)

        def data(self, status, value):
            self.send_data(status, json.dumps(value, ensure_ascii=True).encode(), "application/json; charset=utf-8")

        def valid_host(self):
            port = self.server.server_address[1]
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def allowed(self):
            if not self.valid_host():
                self.data(403, {"error":"Loopback host required."})
                return False
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                self.data(403, {"error":"Cross-site access refused."})
                return False
            return True

        def do_GET(self):
            if not self.allowed(): return
            path = urlsplit(self.path).path
            if path in STATIC:
                name, kind = STATIC[path]
                self.send_data(200, (ROOT / name).read_bytes(), kind)
            elif path == "/api/models":
                self.data(200, studio.models())
            elif path == "/api/atlas":
                self.data(200, studio.atlas.list())
            elif path == "/api/cortex/runtime":
                self.data(200, studio.cortex_runtime())
            elif path == "/api/nexus/status":
                self.data(200, studio.nexus.summary())
            elif path == "/api/inventory":
                self.data(200, studio.inventory())
            else:
                self.data(404, {"error":"Not found."})

        def do_POST(self):
            if not self.allowed(): return
            if self.headers.get("Origin") != "http://" + self.headers.get("Host", ""):
                self.data(403, {"error":"Same-origin browser request required."}); return
            if self.headers.get_content_type() != "application/json":
                self.data(415, {"error":"JSON required."}); return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                max_body=720_000 if urlsplit(self.path).path=="/api/nexus/pdf" else MAX_BODY
                if not 0 < length <= max_body:
                    self.data(413, {"error":"Request too large or empty."}); return
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict): raise ValueError("Expected a JSON object.")
                if urlsplit(self.path).path == "/api/chat-stream":
                    events=studio.chat_events(payload)
                    self.send_response(200)
                    self.send_header("Content-Type","application/x-ndjson; charset=utf-8")
                    self.send_header("Cache-Control","no-store")
                    self.send_header("X-Content-Type-Options","nosniff")
                    self.send_header("Connection","close")
                    self.end_headers()
                    self.close_connection=True
                    try:
                        for event in events:
                            self.wfile.write(json.dumps(event,ensure_ascii=True).encode()+b"\n")
                            self.wfile.flush()
                    except (BrokenPipeError,ConnectionResetError):
                        events.close()
                    return
                endpoints = {"/api/atlas/save":studio.atlas.save,"/api/atlas/remove":studio.atlas.remove,"/api/atlas/retrieve":studio.atlas_retrieve,"/api/atlas/graph":studio.atlas_graph,"/api/atlas/source":studio.atlas_source,"/api/atlas/compare":studio.atlas_compare,"/api/cortex/graph":studio.cortex_graph,"/api/cortex/source":studio.cortex_source,"/api/cortex/impact":studio.cortex_impact,"/api/nexus/import":studio.nexus_import,"/api/nexus/pdf":lambda p:studio.nexus_import(p,pdf=True),"/api/nexus/delete":studio.nexus_delete,"/api/nexus/inspect":lambda p:studio.nexus.inspect(p.get("collection")),"/api/nexus/clear-vectors":lambda _:studio.clear_vectors(),"/api/nexus/benchmark":studio.benchmark,"/api/retrieve":studio.retrieve, "/api/documents":studio.add,
                             "/api/delete":studio.delete, "/api/evaluate":lambda p:studio.evaluate(p.get("embedding",""),p.get("threshold",0.55)), "/api/agent":studio.agent, "/api/neural-agent":studio.neural_agent}
                handler = endpoints.get(urlsplit(self.path).path)
                if handler is None: self.data(404, {"error":"Not found."}); return
                self.data(200, handler(payload))
            except (ValueError, TypeError, UnicodeError) as exc:
                self.data(400, {"error":str(exc)[:220]})
            except (OSError, TimeoutError):
                self.data(502, {"error":"Local operation failed. Check the database or installed Ollama model."})
            except Exception:
                self.data(500, {"error":"Local service error. Check configuration."})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--database", type=Path, default=ROOT / ".forge-studio.sqlite")
    parser.add_argument("--enable-ollama", action="store_true", help="Explicitly enable local models only; install and verify models offline first.")
    args = parser.parse_args()
    server = make_server(args.port, args.database, args.enable_ollama)
    print(f"FORGE / Intelligence Studio: http://127.0.0.1:{server.server_address[1]}", flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
