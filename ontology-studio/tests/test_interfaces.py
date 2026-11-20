"""MCP server, HTTP API and search on the synthetic fixture (keyword strategy, no models)."""

import asyncio
import sys

import numpy as np
from fastapi.testclient import TestClient
from mcp import Client, StdioServerParameters

from ontology_studio.api import create_app
from ontology_studio.mcp_server import create_server
from ontology_studio.search import build_index, recall_at, reciprocal_rank, rrf, search
from ontology_studio.service import Service
from ontology_studio.studio import Studio

VALID_CR = {
    "cr_id": "cr-mcp-1",
    "base_release": "0.1.0",
    "author_id": "ai:agent",
    "author_type": "ai",
    "model_snapshot_id": "ollama/x@sha256:" + "0" * 64 + "#q",
    "prompt_sha256": "b" * 64,
    "rationale": "synonym found in a narrative",
    "operations": [
        {"op": "set_label", "code": "A0506", "label": "Synthetic stuck part", "kind": "alt"}
    ],
}


def test_keyword_search_and_metrics(module_root):
    st = Studio(module_root)
    st.init()
    index = build_index(st.store_for("0.1.0"), [], "0.1.0", None)
    res = search(index, "Synthetic Mechanical Jam", "keyword", k=3)
    assert res.hits[0].answer == "A0506" and res.ontology_version == "0.1.0"
    fact = search(index, "FDA Medical Device Problem code 9010", "keyword", k=3)
    assert fact.answers(3)[0] == "A0506"
    assert recall_at(["x", "A05"], ["A05"], 1) == 0.0 and recall_at(["x", "A05"], ["A05"], 2) == 1.0
    assert reciprocal_rank(["x", "A05"], ["A05"]) == 0.5
    fused = rrf(np.array([3.0, 1.0, 2.0]), np.array([1.0, 3.0, 2.0]))
    assert fused[2] > 0 and np.argmax(fused) in (0, 1, 2)


def test_mcp_tools_in_process(module_root):
    st = Studio(module_root)
    server = create_server(Service(st))

    async def run():
        async with Client(server) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            assert "propose_change" in names and not any("apply" in n for n in names)
            hit = await client.call_tool("lookup_concept", {"code": "A0506"})
            assert hit.structured_content["found"] is True
            guard = await client.call_tool("check_codes", {"codes": ["A0506", "A999999"]})
            assert guard.structured_content["rejected"] == ["A999999"]
            prop = await client.call_tool("propose_change", {"change_request": VALID_CR})
            assert prop.structured_content["status"] == "awaiting review"
            bad = await client.call_tool("sparql_select", {"query": "DELETE WHERE { ?s ?p ?o }"})
            assert bad.is_error

    asyncio.run(run())
    assert st.current == "0.1.0"  # proposing never publishes


def test_mcp_server_over_stdio(module_root):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "ontology_studio.mcp_server"],
        env={"ONTO_ROOT": str(module_root), "PATH": "/usr/bin:/bin"},
    )

    async def run():
        async with Client(params) as client:
            res = await client.call_tool("lookup_concept", {"code": "A140801"})
            return res.structured_content

    out = asyncio.run(run())
    assert out["found"] and out["broader"] == ["A1408"]


def test_http_api_and_review_page(module_root):
    client = TestClient(create_app(Service(Studio(module_root))))
    assert client.get("/concepts/A0506").json()["pref_label"] == "Synthetic Mechanical Jam"
    assert client.get("/concepts/Z0001").status_code == 404
    assert client.get("/search", params={"q": "jam"}).json()["hits"][0]["answer"] == "A0506"
    assert (
        client.post("/sparql", params={"query": "INSERT DATA { <a:b> <a:c> <a:d> }"}).status_code
        == 400
    )
    rows = client.post(
        "/sparql",
        params={"query": "SELECT ?c WHERE { ?c a <http://www.w3.org/2004/02/skos/core#Concept> }"},
    ).json()["rows"]
    assert len(rows) >= 14
    assert client.post("/changes", json=VALID_CR).json()["status"] == "awaiting review"
    page = client.get("/review").text
    assert "cr-mcp-1" in page and "awaiting review" in page and "the AI cannot sign" in page
