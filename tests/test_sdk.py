"""The whole diagnose command, through the real Anthropic SDK, against a local stand-in server."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import answer

from bfa import cli
from bfa.report import Result

THINKING = {"type": "thinking", "thinking": "", "signature": "signed"}


def events(blocks, stop):
    counts = {"input_tokens": 1000, "output_tokens": 1}
    counts |= {"cache_read_input_tokens": 500, "cache_creation_input_tokens": 200}
    message = {"id": "msg_1", "type": "message", "role": "assistant", "content": []}
    message |= {"model": "claude-opus-5-6", "stop_reason": None, "usage": counts}
    yield {"type": "message_start", "message": message}
    for index, block in enumerate(blocks):
        start = block | ({"input": {}} if block["type"] == "tool_use" else {})
        yield {"type": "content_block_start", "index": index, "content_block": start}
        if block["type"] == "tool_use":
            text = json.dumps(block["input"])
            for piece in (text[:7], text[7:]):
                delta = {"type": "input_json_delta", "partial_json": piece}
                yield {"type": "content_block_delta", "index": index, "delta": delta}
        yield {"type": "content_block_stop", "index": index}
    yield {
        "type": "message_delta",
        "delta": {"stop_reason": stop, "stop_sequence": None},
        "usage": {"output_tokens": 100},
    }
    yield {"type": "message_stop"}


def tool(id, name, args):
    return {"type": "tool_use", "id": id, "name": name, "input": args}


@pytest.fixture
def server(monkeypatch):
    replies = [
        [THINKING, tool("t1", "read_file", {"path": "app/calc.py"})],
        [THINKING, tool("t2", "submit_diagnosis", answer())],
    ]
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            seen.append((dict(self.headers), json.loads(self.rfile.read(size))))
            body = "".join(
                f"event: {e['type']}\ndata: {json.dumps(e)}\n\n"
                for e in events(replies[len(seen) - 1], "tool_use")
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{httpd.server_port}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    yield seen
    httpd.shutdown()
    httpd.server_close()


def test_diagnose_command(server, repo, tmp_path, monkeypatch, capsys):
    log = tmp_path / "build.log"
    log.write_text("E   assert 0 == 4\n##[error]Process completed with exit code 1.\n")
    out, ledger = tmp_path / "d.json", tmp_path / "ledger.jsonl"
    arguments = ["bfa", "diagnose", "--log", str(log), "--workspace", str(repo), "--print"]
    monkeypatch.setattr("sys.argv", [*arguments, "--out", str(out), "--ledger", str(ledger)])
    assert cli.main() == 0
    assert "add() subtracts." in capsys.readouterr().out.replace("\\", "")

    headers, first = server[0]
    assert "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    assert first["model"] == "claude-opus-5-6" and first["fallbacks"] == "default"
    assert first["cache_control"] == {"type": "ephemeral"} and "tool_choice" not in first
    second = server[1][1]
    assert second["messages"][:1] == first["messages"]
    # Reasoning blocks must go back exactly as they came.
    assert second["messages"][1]["content"][0] == THINKING
    assert second["messages"][2]["content"][0]["tool_use_id"] == "t1"

    stats = Result.load(out).stats
    assert stats.turns == 2 and stats.output_tokens == 200 and stats.cache_read_tokens == 1000
    expected = 2 * (1000 * 4 + 100 * 20 + 500 * 0.20 + 200 * 5) / 1_000_000
    assert stats.cost_usd == pytest.approx(expected)
    assert json.loads(ledger.read_text())["cost_usd"] == stats.cost_usd
