"""Content-addressed response cache.

Entries are JSON objects keyed by the SHA-256 of a canonical request. New entries are
appended to ``live.jsonl`` and flushed to disk one by one, so an interrupted job keeps
everything it finished. ``compact`` folds every shard into one deterministic gzip file
(sorted keys, zero mtime) so the committed cache diffs cleanly.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

LIVE = "live.jsonl"


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def request_key(request: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(request).encode()).hexdigest()


def _iter_shard(path: Path) -> Iterator[dict[str, Any]]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


class ResponseCache:
    def __init__(self, directory: Path) -> None:
        self.directory = Path(directory)
        self._entries: dict[str, dict[str, Any]] = {}
        if self.directory.exists():
            for shard in self.shards():
                for entry in _iter_shard(shard):
                    self._entries[entry["key"]] = entry

    def shards(self) -> list[Path]:
        if not self.directory.exists():
            return []
        return sorted(
            p for p in self.directory.iterdir() if p.name.endswith((".jsonl", ".jsonl.gz"))
        )

    def __contains__(self, key: str) -> bool:
        return key in self._entries

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, key: str) -> dict[str, Any] | None:
        return self._entries.get(key)

    def put(self, entry: dict[str, Any]) -> None:
        if "key" not in entry:
            raise ValueError("cache entries need a key")
        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / LIVE).open("a", encoding="utf-8") as fh:
            fh.write(canonical_json(entry) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        self._entries[entry["key"]] = entry

    def compact(self, name: str = "cache") -> Path:
        """Write all entries to ``<name>.jsonl.gz`` and remove the other shards."""
        self.directory.mkdir(parents=True, exist_ok=True)
        target = self.directory / f"{name}.jsonl.gz"
        body = "".join(canonical_json(self._entries[k]) + "\n" for k in sorted(self._entries))
        buf = io.BytesIO()
        with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
            gz.write(body.encode("utf-8"))
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(buf.getvalue())
        old = [s for s in self.shards() if s != target]
        tmp.replace(target)
        for s in old:
            s.unlink()
        return target
