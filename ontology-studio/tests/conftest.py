import hashlib
import json
import shutil
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
MODULE = HERE.parent
FIXTURE = HERE / "fixtures" / "terminology.txt"


@pytest.fixture
def module_root(tmp_path: Path) -> Path:
    """A throwaway module root with the synthetic fixture terminology pinned."""
    root = tmp_path / "ontology-studio"
    (root / "data" / "raw").mkdir(parents=True)
    shutil.copy(FIXTURE, root / "data" / "raw" / "FDA-CDRH_NCIt_Terminology_Subsets.txt")
    shutil.copytree(MODULE / "contracts", root / "contracts")
    raw = FIXTURE.read_bytes()
    (root / "sources.json").write_text(
        json.dumps(
            {
                "terminology": {
                    "title": "synthetic fixture terminology",
                    "url": "urn:v2e:fixture:terminology",
                    "filename": "FDA-CDRH_NCIt_Terminology_Subsets.txt",
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "bytes": len(raw),
                    "licence": "synthetic",
                }
            }
        )
    )
    return root
