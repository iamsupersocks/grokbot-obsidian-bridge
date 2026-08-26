"""In-process Streamable HTTP stand-in for Optimike."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


class FakeUpstream(ThreadingHTTPServer):
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.stream_chunks: list[bytes] = [
            b"event: message\ndata: {\"ok\":true}\n\n",
            b"event: message\ndata: {\"done\":true}\n\n",
        ]
        self.fixed_session = "sess-test-1"
        super().__init__(("127.0.0.1", 0), self._handler())
        self.thread = threading.Thread(target=self.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self.server_address[:2]
        return f"http://{host}:{port}/mcp"

    def start(self) -> "FakeUpstream":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
        self.thread.join(timeout=2)

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args: object) -> None:
                return

            def _record(self, body: bytes) -> None:
                server.requests.append(
                    {
                        "method": self.command,
                        "path": self.path,
                        "headers": {key.lower(): value for key, value in self.headers.items()},
                        "body": body,
                    }
                )

            def _read(self) -> bytes:
                length = int(self.headers.get("Content-Length") or 0)
                return self.rfile.read(length) if length else b""

            def do_GET(self) -> None:
                self._handle()

            def do_POST(self) -> None:
                self._handle()

            def do_DELETE(self) -> None:
                self._handle()

            def _handle(self) -> None:
                body = self._read()
                self._record(body)
                accept = (self.headers.get("Accept") or "").lower()
                if "text/event-stream" in accept and self.command == "GET":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("mcp-session-id", server.fixed_session)
                    self.send_header("Set-Cookie", "session=should-not-leak")
                    self.send_header("Server", "optimike-fake")
                    self.send_header("X-Powered-By", "should-not-leak")
                    self.end_headers()
                    for chunk in server.stream_chunks:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                    return
                payload = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {
                        "ok": True,
                        "echo_session": self.headers.get("mcp-session-id"),
                        "method": self.command,
                    },
                }
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("mcp-session-id", server.fixed_session)
                self.send_header("Set-Cookie", "session=should-not-leak")
                self.send_header("Server", "optimike-fake")
                self.send_header("X-Powered-By", "should-not-leak")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        return Handler
