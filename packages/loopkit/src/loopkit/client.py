"""The one model client every module uses.

It pins a model snapshot (never an alias), caches each request and response by content
hash, counts tokens and seconds, and can run fully offline from the cache, which is how
``make ledgers`` and CI reproduce every figure without keys or model servers.

Snapshot IDs:

- ``ollama/<tag>@sha256:<manifest digest>#<quantization>``. The Ollama manifest digest is
  the content hash of the manifest that lists the weights layer, so it pins the weights.
- ``openai-compatible/<served name>@sha256:<weights digest>#<quantization>`` for a local
  OpenAI-compatible server (vLLM, llama.cpp); the digest is computed from the weights
  file by whoever starts the server and passed in here.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from loopkit.cache import ResponseCache, request_key
from loopkit.trace import Tracer, genai_attributes


class CacheMiss(RuntimeError):
    """Raised in offline mode when a request is not in the cache."""


class SnapshotMismatch(RuntimeError):
    """Raised when the model a server would use differs from the pinned snapshot."""


@dataclass(frozen=True)
class Snapshot:
    provider: str
    model: str
    digest: str
    quantization: str

    @classmethod
    def parse(cls, text: str) -> Snapshot:
        try:
            provider, rest = text.split("/", 1)
            model, rest = rest.rsplit("@", 1)
            digest, quant = rest.split("#", 1)
        except ValueError as exc:
            raise ValueError(f"not a snapshot id: {text!r}") from exc
        if not digest.startswith("sha256:") or len(digest) < 19:
            raise ValueError(f"snapshot {text!r} lacks a sha256 digest")
        if provider not in {"ollama", "openai-compatible"}:
            raise ValueError(f"unknown provider {provider!r}")
        return cls(provider, model, digest, quant)

    def __str__(self) -> str:
        return f"{self.provider}/{self.model}@{self.digest}#{self.quantization}"

    def with_adapter(self, adapter_digest: str, config_hash: str) -> Snapshot:
        """Snapshot of a fine-tuned model: base weights plus adapter digest and config hash."""
        for d in (adapter_digest, config_hash):
            if not d.startswith("sha256:"):
                raise ValueError("adapter and config digests must be sha256:<hex>")
        quant = f"{self.quantization}+adapter={adapter_digest}+config={config_hash}"
        return Snapshot(self.provider, self.model, self.digest, quant)

    @property
    def adapter(self) -> str | None:
        for part in self.quantization.split("+"):
            if part.startswith("adapter="):
                return part.split("=", 1)[1]
        return None

    @property
    def family(self) -> str:
        """Model family used to keep judges and systems under test apart."""
        name = self.model.lower()
        for fam in ("qwen", "llama", "gemma", "mistral", "phi", "smollm", "deepseek", "granite"):
            if fam in name:
                return fam
        return name.split(":")[0]


@dataclass(frozen=True)
class ChatResult:
    text: str
    input_tokens: int
    output_tokens: int
    seconds: float
    cached: bool
    snapshot_id: str
    key: str
    finish_reason: str


def _post(url: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data: dict[str, Any] = json.load(resp)
    return data


def _get(url: str, timeout: float) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        data: dict[str, Any] = json.load(resp)
    return data


def ollama_host() -> str:
    return os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")


def resolve_ollama_snapshot(tag: str, host: str | None = None) -> Snapshot:
    """Pin a local Ollama tag to its current manifest digest and quantization."""
    tags = _get(f"{host or ollama_host()}/api/tags", timeout=30)
    for m in tags.get("models", []):
        if m["name"] == tag or m.get("model") == tag:
            return Snapshot(
                "ollama", tag, f"sha256:{m['digest']}", m["details"].get("quantization_level", "")
            )
    raise SnapshotMismatch(f"model {tag!r} is not available in the local Ollama store")


def offline_mode() -> bool:
    return os.environ.get("LOOPKIT_OFFLINE", "").lower() in {"1", "true", "yes"}


class ModelClient:
    def __init__(
        self,
        snapshot: str | Snapshot,
        cache_dir: Path,
        *,
        base_url: str | None = None,
        offline: bool | None = None,
        usage_log: Path | None = None,
        tracer: Tracer | None = None,
        timeout: float = 900.0,
        store_messages: bool = False,
    ) -> None:
        self.snapshot = snapshot if isinstance(snapshot, Snapshot) else Snapshot.parse(snapshot)
        self.cache = ResponseCache(Path(cache_dir))
        self.base_url = (base_url or ollama_host()).rstrip("/")
        self.offline = offline_mode() if offline is None else offline
        env_log = os.environ.get("LOOPKIT_USAGE_LOG")
        self.usage_log = usage_log or (Path(env_log) if env_log else None)
        self.tracer = tracer
        self.timeout = timeout
        # Cached entries keep the request messages only when asked: prompts may carry
        # complaint narratives or terminology text that must not be redistributed.
        self.store_messages = store_messages
        self._verified = False

    @property
    def snapshot_id(self) -> str:
        return str(self.snapshot)

    def _verify(self) -> None:
        if self._verified:
            return
        if self.snapshot.provider == "ollama":
            live = resolve_ollama_snapshot(self.snapshot.model, self.base_url)
            if live.digest != self.snapshot.digest:
                raise SnapshotMismatch(
                    f"{self.snapshot.model}: local digest {live.digest} differs from pinned "
                    f"{self.snapshot.digest}"
                )
        self._verified = True

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        seed: int = 0,
        max_tokens: int | None = None,
        json_schema: dict[str, Any] | None = None,
        think: bool | None = None,
        num_ctx: int | None = None,
        purpose: str = "",
    ) -> ChatResult:
        request: dict[str, Any] = {
            "op": "chat",
            "snapshot": self.snapshot_id,
            "messages": messages,
            "temperature": temperature,
            "seed": seed,
            "max_tokens": max_tokens,
            "json_schema": json_schema,
            "think": think,
            "num_ctx": num_ctx,
        }
        key = request_key(request)
        hit = self.cache.get(key)
        if hit is not None:
            result = ChatResult(cached=True, key=key, **hit["response"])
            self._log(result, purpose)
            return result
        if self.offline:
            raise CacheMiss(f"offline and not cached: {key[:16]} ({purpose or 'chat'})")
        self._verify()
        t0 = time.monotonic()
        if self.snapshot.provider == "ollama":
            response = self._ollama_chat(request)
        else:
            response = self._openai_chat(request)
        response["seconds"] = round(time.monotonic() - t0, 4)
        response["snapshot_id"] = self.snapshot_id
        stored = (
            request
            if self.store_messages
            else {
                **request,
                "messages": [
                    {"role": m["role"], "chars": len(m["content"])} for m in request["messages"]
                ],
            }
        )
        self.cache.put(
            {
                "key": key,
                "request": stored,
                "response": response,
                "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
        )
        result = ChatResult(cached=False, key=key, **response)
        self._log(result, purpose)
        return result

    def _ollama_chat(self, request: dict[str, Any]) -> dict[str, Any]:
        options: dict[str, Any] = {"temperature": request["temperature"], "seed": request["seed"]}
        # CPU thread count is a speed setting, not part of the request identity, so it is
        # left out of the cache key; LOOPKIT_OLLAMA_NUM_THREAD sets it when present.
        threads = os.environ.get("LOOPKIT_OLLAMA_NUM_THREAD")
        if threads:
            options["num_thread"] = int(threads)
        if request["max_tokens"] is not None:
            options["num_predict"] = request["max_tokens"]
        if request["num_ctx"] is not None:
            options["num_ctx"] = request["num_ctx"]
        payload: dict[str, Any] = {
            "model": self.snapshot.model,
            "messages": request["messages"],
            "stream": False,
            "options": options,
        }
        if request["json_schema"] is not None:
            payload["format"] = request["json_schema"]
        if request["think"] is not None:
            payload["think"] = request["think"]
        data = _post(f"{self.base_url}/api/chat", payload, self.timeout)
        return {
            "text": data["message"]["content"],
            "input_tokens": int(data.get("prompt_eval_count", 0)),
            "output_tokens": int(data.get("eval_count", 0)),
            "finish_reason": str(data.get("done_reason", "stop")),
        }

    def _openai_chat(self, request: dict[str, Any]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.snapshot.model,
            "messages": request["messages"],
            "temperature": request["temperature"],
            "seed": request["seed"],
        }
        if request["max_tokens"] is not None:
            payload["max_tokens"] = request["max_tokens"]
        if request["json_schema"] is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": request["json_schema"]},
            }
        data = _post(f"{self.base_url}/v1/chat/completions", payload, self.timeout)
        choice = data["choices"][0]
        usage = data.get("usage", {})
        return {
            "text": choice["message"]["content"] or "",
            "input_tokens": int(usage.get("prompt_tokens", 0)),
            "output_tokens": int(usage.get("completion_tokens", 0)),
            "finish_reason": str(choice.get("finish_reason", "stop")),
        }

    def embed(self, texts: list[str], *, purpose: str = "", dtype: str = "float32") -> np.ndarray:
        """Embeddings, cached per text, returned as a float32 matrix.

        ``dtype="float16"`` halves the size of cached vectors; the returned matrix is
        float32 either way.
        """
        out: list[np.ndarray | None] = []
        missing: list[tuple[int, str, str]] = []
        for i, text in enumerate(texts):
            key = request_key({"op": "embed", "snapshot": self.snapshot_id, "input": text})
            hit = self.cache.get(key)
            if hit is None:
                out.append(None)
                missing.append((i, text, key))
            else:
                stored = np.dtype(hit["response"].get("dtype", "float32"))
                raw = np.frombuffer(base64.b64decode(hit["response"]["vector"]), stored)
                out.append(raw.astype(np.float32))
        if missing:
            if self.offline:
                raise CacheMiss(f"offline and {len(missing)} embedding(s) not cached ({purpose})")
            self._verify()
            for start in range(0, len(missing), 64):
                batch = missing[start : start + 64]
                t0 = time.monotonic()
                data = _post(
                    f"{self.base_url}/api/embed",
                    {"model": self.snapshot.model, "input": [t for _, t, _ in batch]},
                    self.timeout,
                )
                secs = (time.monotonic() - t0) / len(batch)
                for (i, text, key), vec in zip(batch, data["embeddings"], strict=True):
                    arr = np.asarray(vec, dtype=np.float32)
                    packed = arr.astype(np.dtype(dtype))
                    stored_input = text if self.store_messages else {"chars": len(text)}
                    self.cache.put(
                        {
                            "key": key,
                            "request": {
                                "op": "embed",
                                "input": stored_input,
                                "snapshot": self.snapshot_id,
                            },
                            "response": {
                                "vector": base64.b64encode(packed.tobytes()).decode(),
                                "dtype": dtype,
                                "seconds": round(secs, 5),
                            },
                        }
                    )
                    out[i] = packed.astype(np.float32)
        return np.vstack([v for v in out if v is not None])

    def _log(self, result: ChatResult, purpose: str) -> None:
        if self.tracer is not None:
            with self.tracer.span(
                f"chat {self.snapshot.model}",
                genai_attributes(
                    operation="chat",
                    provider=self.snapshot.provider,
                    request_model=self.snapshot.model,
                    response_model=self.snapshot.model,
                    input_tokens=result.input_tokens,
                    output_tokens=result.output_tokens,
                    finish_reasons=[result.finish_reason],
                ),
                kind="SPAN_KIND_CLIENT",
            ) as sp:
                sp.set("loopkit.snapshot_id", self.snapshot_id)
                sp.set("loopkit.cached", result.cached)
                sp.set("loopkit.request_key", result.key)
                sp.set("loopkit.model_seconds", result.seconds)
        if self.usage_log is None:
            return
        self.usage_log.parent.mkdir(parents=True, exist_ok=True)
        with self.usage_log.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "snapshot": self.snapshot_id,
                        "purpose": purpose,
                        "cached": result.cached,
                        "input_tokens": result.input_tokens,
                        "output_tokens": result.output_tokens,
                        "seconds": result.seconds,
                    }
                )
                + "\n"
            )
