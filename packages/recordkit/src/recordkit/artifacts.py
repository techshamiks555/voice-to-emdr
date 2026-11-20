"""Write-once, content-addressed artifact store on the local filesystem.

Files are stored under their SHA-256 and made read-only; an existing file is never
rewritten, and a stored file whose bytes no longer match its name is reported as
tampered. The production mapping would be S3 Object Lock in compliance mode; that is a
design note only and is not deployed.
"""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path


class ArtifactTampered(RuntimeError):
    pass


class ArtifactStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def path_for(self, sha256: str) -> Path:
        return self.root / sha256[:2] / sha256[2:4] / sha256

    def put(self, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        path = self.path_for(digest)
        if path.exists():
            self.verify(digest)
            return digest
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("xb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        os.link(tmp, path)  # fails if another writer created the file first
        tmp.unlink()
        return digest

    def get(self, sha256: str) -> bytes:
        data = self.path_for(sha256).read_bytes()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise ArtifactTampered(f"artifact {sha256} does not match its hash")
        return data

    def verify(self, sha256: str) -> None:
        self.get(sha256)

    def uri(self, sha256: str) -> str:
        return self.path_for(sha256).resolve().as_uri()
