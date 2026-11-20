"""The client against a local stand-in for the Ollama HTTP API (no model needed)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

from loopkit.cache import ResponseCache
from loopkit.checkpoint import run_items
from loopkit.client import CacheMiss, ModelClient, Snapshot, SnapshotMismatch
from loopkit.trace import Tracer, read_spans

DIGEST = "ab" * 32


class FakeOllama(BaseHTTPRequestHandler):
    calls: ClassVar[list[dict]] = []
    digest = DIGEST

    def log_message(self, *args):
        pass

    def _send(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(
            {
                "models": [
                    {
                        "name": "tiny:1b",
                        "model": "tiny:1b",
                        "digest": self.digest,
                        "details": {"quantization_level": "Q4_K_M"},
                    }
                ]
            }
        )

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOllama.calls.append({"path": self.path, **payload})
        if self.path == "/api/embed":
            self._send({"embeddings": [[float(len(t)), 1.0] for t in payload["input"]]})
            return
        text = payload["messages"][-1]["content"].upper()
        self._send(
            {
                "message": {"content": text},
                "prompt_eval_count": 7,
                "eval_count": 3,
                "done_reason": "stop",
            }
        )


@pytest.fixture
def server():
    FakeOllama.calls = []
    FakeOllama.digest = DIGEST
    httpd = HTTPServer(("127.0.0.1", 0), FakeOllama)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


SNAP = f"ollama/tiny:1b@sha256:{DIGEST}#Q4_K_M"


def test_snapshot_parsing():
    s = Snapshot.parse(SNAP)
    assert (s.provider, s.model, s.quantization) == ("ollama", "tiny:1b", "Q4_K_M")
    assert str(s) == SNAP
    assert Snapshot.parse("ollama/qwen3:8b@sha256:" + "0" * 64 + "#Q4_K_M").family == "qwen"
    with pytest.raises(ValueError):
        Snapshot.parse("ollama/qwen3:8b")
    tuned = s.with_adapter("sha256:" + "1" * 64, "sha256:" + "2" * 64)
    assert Snapshot.parse(str(tuned)) == tuned
    assert tuned.adapter == "sha256:" + "1" * 64 and tuned.digest == s.digest


def test_chat_caches_counts_and_traces(server, tmp_path: Path):
    tracer = Tracer(tmp_path / "trace.jsonl")
    usage = tmp_path / "usage.jsonl"
    c = ModelClient(SNAP, tmp_path / "cache", base_url=server, usage_log=usage, tracer=tracer)
    msgs = [{"role": "user", "content": "hello"}]
    r1 = c.chat(msgs, seed=1, purpose="t")
    r2 = c.chat(msgs, seed=1, purpose="t")
    assert r1.text == "HELLO" and not r1.cached and r2.cached
    assert (r1.input_tokens, r1.output_tokens) == (7, 3)
    chats = [x for x in FakeOllama.calls if x["path"] == "/api/chat"]
    assert len(chats) == 1 and chats[0]["options"] == {"temperature": 0.0, "seed": 1}
    assert len(usage.read_text().splitlines()) == 2
    spans = read_spans(tmp_path / "trace.jsonl")
    keys = {a["key"] for a in spans[0]["attributes"]}
    assert {
        "gen_ai.operation.name",
        "gen_ai.provider.name",
        "gen_ai.request.model",
        "gen_ai.usage.input_tokens",
        "gen_ai.usage.output_tokens",
    } <= keys

    offline = ModelClient(SNAP, tmp_path / "cache", base_url="http://127.0.0.1:9", offline=True)
    assert offline.chat(msgs, seed=1).text == "HELLO"
    with pytest.raises(CacheMiss):
        offline.chat(msgs, seed=2)


def test_cache_keeps_no_prompt_or_input_text_by_default(server, tmp_path: Path):
    c = ModelClient(SNAP, tmp_path / "cache", base_url=server)
    c.chat([{"role": "user", "content": "secret narrative text"}])
    c.embed(["another private text"], dtype="float16")
    raw = (tmp_path / "cache" / "live.jsonl").read_text()
    assert "secret narrative" not in raw and "private text" not in raw
    assert '"dtype": "float16"' in raw or '"dtype":"float16"' in raw
    kept = ModelClient(SNAP, tmp_path / "kept", base_url=server, store_messages=True)
    kept.chat([{"role": "user", "content": "synthetic prompt"}])
    assert "synthetic prompt" in (tmp_path / "kept" / "live.jsonl").read_text()


def test_snapshot_mismatch_blocks_live_calls(server, tmp_path: Path):
    FakeOllama.digest = "cd" * 32
    c = ModelClient(SNAP, tmp_path / "cache", base_url=server)
    with pytest.raises(SnapshotMismatch):
        c.chat([{"role": "user", "content": "x"}])


def test_embeddings_are_cached_per_text(server, tmp_path: Path):
    c = ModelClient(SNAP, tmp_path / "cache", base_url=server)
    m1 = c.embed(["ab", "abcd"])
    m2 = c.embed(["abcd", "xyz"])
    assert m1.shape == (2, 2) and m1[1, 0] == 4.0 and m2[0, 0] == 4.0
    embeds = [x for x in FakeOllama.calls if x["path"] == "/api/embed"]
    assert [x["input"] for x in embeds] == [["ab", "abcd"], ["xyz"]]


def test_cache_compaction_is_deterministic(tmp_path: Path):
    cache = ResponseCache(tmp_path / "c")
    for i in range(5):
        cache.put({"key": f"k{i}", "response": {"text": str(i)}})
    p = cache.compact()
    first = p.read_bytes()
    again = ResponseCache(tmp_path / "c")
    assert len(again) == 5 and again.get("k3")["response"]["text"] == "3"
    assert again.compact().read_bytes() == first
    assert [s.name for s in again.shards()] == ["cache.jsonl.gz"]


def test_run_items_resumes_after_interruption(tmp_path: Path):
    out = tmp_path / "results.jsonl"
    seen = []

    def work(x):
        seen.append(x)
        if x == 3 and len(seen) == 4:
            raise RuntimeError("interrupted")
        return {"square": x * x}

    with pytest.raises(RuntimeError):
        run_items(range(6), str, work, out)
    results = run_items(range(6), str, work, out)
    assert [r["square"] for r in results] == [0, 1, 4, 9, 16, 25]
    assert seen == [0, 1, 2, 3, 3, 4, 5]
