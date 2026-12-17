# -*- coding: utf-8 -*-
"""mock_comfyui.py — 无 GPU 的 ComfyUI HTTP 最小桩，供回归测试用。

实现端点：/system_stats、/prompt、/history/<id>、/view、/free、/queue、/interrupt
用法：python mock_comfyui.py --port 18188
"""
from __future__ import annotations

import argparse
import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

FAKE_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64


class MockState:
    def __init__(self, output_root=None):
        self.prompts = {}
        self.view_hits = 0
        self.free_hits = 0
        self.output_root = output_root
        self.written = []


def _find_filename_prefix(prompt):
    for node in prompt.values():
        if not isinstance(node, dict):
            continue
        prefix = (node.get("inputs") or {}).get("filename_prefix")
        if isinstance(prefix, str) and prefix:
            return prefix
    return None


class Handler(BaseHTTPRequestHandler):
    state: MockState  # 由 make_server 注入

    def log_message(self, fmt, *args):  # 静默
        return

    def _send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, data: bytes, content_type="application/octet-stream"):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/system_stats":
            self._send_json({"system": {"comfyui_version": "0.0.0-mock", "python_version": "3.x"}})
            return
        if parsed.path == "/queue":
            self._send_json({"queue_running": [], "queue_pending": []})
            return
        if parsed.path.startswith("/history/"):
            prompt_id = parsed.path.rsplit("/", 1)[-1]
            record = self.state.prompts.get(prompt_id)
            if record is None:
                self._send_json({})
                return
            self._send_json(
                {
                    prompt_id: {
                        "prompt": [],
                        "outputs": {
                            "9": {
                                "images": [
                                    {
                                        "filename": record["filename"],
                                        "subfolder": "mock",
                                        "type": "output",
                                    }
                                ]
                            }
                        },
                        "status": {"status_str": "success", "completed": True},
                    }
                }
            )
            return
        if parsed.path == "/view":
            self.state.view_hits += 1
            self._send_bytes(FAKE_MP4, "video/mp4")
            return
        self._send_json({"error": "not found", "path": parsed.path}, status=404)

    def do_POST(self):
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        if parsed.path == "/prompt":
            try:
                payload = json.loads(raw.decode("utf-8"))
            except ValueError:
                self._send_json({"error": "bad json"}, status=400)
                return
            prompt_id = uuid.uuid4().hex
            filename_prefix = _find_filename_prefix(payload.get("prompt") or {})
            if filename_prefix and self.state.output_root:
                out_file = (
                    self.state.output_root / "output" / (filename_prefix + "_00001_.mp4")
                )
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(FAKE_MP4)
                self.state.written.append(str(out_file))
            self.state.prompts[prompt_id] = {
                "prompt": payload,
                "filename": "mock_{0}.mp4".format(len(self.state.prompts) + 1),
            }
            self._send_json({"prompt_id": prompt_id, "number": len(self.state.prompts), "node_errors": {}})
            return
        if parsed.path == "/free":
            self.state.free_hits += 1
            self._send_json({})
            return
        if parsed.path == "/interrupt":
            self._send_json({})
            return
        self._send_json({"error": "not found", "path": parsed.path}, status=404)


def make_server(host="127.0.0.1", port=0, output_root=None):
    state = MockState(output_root=output_root)
    handler = type("BoundHandler", (Handler,), {"state": state})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server, state


def start_mock(host="127.0.0.1", port=0, output_root=None):
    """返回 (server, state, base_url)；在 daemon 线程里服务。"""
    server, state = make_server(host, port, output_root=output_root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://{0}:{1}".format(host, server.server_address[1])
    return server, state, base


def main(argv=None):
    parser = argparse.ArgumentParser(description="ComfyUI HTTP mock")
    parser.add_argument("--port", type=int, default=18188)
    args = parser.parse_args(argv)
    server, _state = make_server(port=args.port)
    print("mock ComfyUI listening on http://127.0.0.1:{0}".format(server.server_address[1]))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
