"""MCP server: read tools plus ``propose_change``. Agents cannot apply changes.

Run with ``onto-mcp`` (stdio). Uses the MCP Python SDK 2.x ``MCPServer`` API.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mcp.server import MCPServer

from ontology_studio.service import Service
from ontology_studio.studio import Studio


def create_server(service: Service) -> MCPServer:
    server = MCPServer(
        "ontology-studio",
        instructions=(
            "Medical-device problem terminology (IMDRF codes as identifiers) and 21 CFR 803 "
            "paragraphs, from a pinned ontology release. Read tools only, plus propose_change, "
            "which queues a change for human review; nothing here can apply a change."
        ),
    )

    @server.tool()
    def lookup_concept(code: str) -> dict[str, Any]:
        """Look up an IMDRF code in the pinned ontology release."""
        return service.lookup(code)

    @server.tool()
    def check_codes(codes: list[str]) -> dict[str, Any]:
        """Return which codes exist and are current; reject any others before using them."""
        return service.check_codes(codes)

    @server.tool()
    def search_ontology(query: str, strategy: str = "keyword", k: int = 10) -> dict[str, Any]:
        """Search concepts, regulation paragraphs and facts. Strategies: keyword, vector,
        hybrid, graph, hypergraph, agentic (all but keyword need the embedding model)."""
        return service.search(query, strategy, k)

    @server.tool()
    def regulation_paragraph(paragraph_id: str) -> dict[str, Any]:
        """Text of a 21 CFR 803 paragraph, e.g. '21 CFR 803.50(a)(1)'."""
        return service.paragraph(paragraph_id)

    @server.tool()
    def sparql_select(query: str) -> dict[str, Any]:
        """Run a read-only SPARQL query over the release (union of all graphs)."""
        return service.sparql(query)

    @server.tool()
    def propose_change(change_request: dict[str, Any]) -> dict[str, Any]:
        """Validate a change request (gates, impact analysis, diff) and queue it as
        'awaiting review'. A human must sign it before it can become a release."""
        return service.propose(change_request)

    return server


def main() -> None:
    root = os.environ.get("ONTO_ROOT")
    server = create_server(Service(Studio.locate(Path(root) if root else None)))
    server.run()


if __name__ == "__main__":
    main()
