#!/usr/bin/env python3
"""Narrow OpenAI Chat Completions relay for the pinned local Ollama model."""
import http.client
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ALLOWED_MODEL = "qwen3.5-35b:32k"
ALLOWED_PATH = "/v1/chat/completions"
# Advisory R1-001: no hard-coded LAN address; override via environment while
# keeping the previous default so behavior is unchanged without configuration.
UPSTREAM_HOST = os.environ.get("OLLAMA_UPSTREAM_HOST", "192.168.0.116")
UPSTREAM_PORT = int(os.environ.get("OLLAMA_UPSTREAM_PORT", "11434"))
MAX_REQUEST_BYTES = 4 * 1024 * 1024
MAX_RESPONSE_BYTES = 16 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "InferenceRelay"
    sys_version = ""

    def log_message(self, fmt, *args):
        return

    def reply(self, status, message):
        body = json.dumps({"error": message}, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_GET(self):
        self.reply(405, "method not allowed")

    def do_HEAD(self):
        self.reply(405, "method not allowed")

    def do_PUT(self):
        self.reply(405, "method not allowed")

    def do_PATCH(self):
        self.reply(405, "method not allowed")

    def do_DELETE(self):
        self.reply(405, "method not allowed")

    def do_OPTIONS(self):
        self.reply(405, "method not allowed")

    def do_POST(self):
        if self.path != ALLOWED_PATH:
            self.reply(404, "not found")
            return
        if self.headers.get("Transfer-Encoding"):
            self.reply(411, "content-length required")
            return
        if self.headers.get_content_type() != "application/json":
            self.reply(415, "application/json required")
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.reply(411, "content-length required")
            return
        if length < 1 or length > MAX_REQUEST_BYTES:
            self.reply(413, "request too large")
            return
        raw = self.rfile.read(length)
        if len(raw) != length:
            self.reply(400, "incomplete request body")
            return
        try:
            payload = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.reply(400, "invalid JSON")
            return
        if not isinstance(payload, dict) or payload.get("model") != ALLOWED_MODEL:
            self.reply(403, "model not allowed")
            return
        stream = payload.get("stream", False)
        if not isinstance(stream, bool):
            self.reply(400, "stream must be boolean")
            return

        conn = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=180)
        response_started = False
        try:
            conn.request(
                "POST",
                ALLOWED_PATH,
                body=raw,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream" if stream else "application/json",
                    "Connection": "close",
                },
            )
            upstream = conn.getresponse()
            content_type = upstream.getheader("Content-Type", "application/json")
            self.send_response(upstream.status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            if stream and upstream.status == 200 and "text/event-stream" in content_type.lower():
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Connection", "close")
                self.end_headers()
                response_started = True
                streamed_bytes = 0
                while True:
                    chunk = upstream.read1(8192)
                    if not chunk:
                        break
                    streamed_bytes += len(chunk)
                    if streamed_bytes > MAX_RESPONSE_BYTES:
                        self.close_connection = True
                        return
                    self.wfile.write((format(len(chunk), "x") + "\r\n").encode("ascii"))
                    self.wfile.write(chunk)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
                self.close_connection = True
            else:
                body = upstream.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    self.reply(502, "upstream response too large")
                    return
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                response_started = True
                self.wfile.write(body)
                self.close_connection = True
        except (OSError, http.client.HTTPException):
            if response_started:
                self.close_connection = True
            elif not self.wfile.closed:
                try:
                    self.reply(502, "inference upstream unavailable")
                except OSError:
                    pass
        finally:
            conn.close()


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
