"""End-to-end MCP tests: a real client, over stdio, against a running backend.

`test_mcp_server.py` covers the tool *implementations* with the HTTP layer
mocked. Nothing there exercises the MCP protocol itself, so a server that had
stopped speaking MCP correctly — a bad tool signature, a crash during the
handshake, logging written to stdout and corrupting the stream — would leave
every existing test green.

That gap mattered more than usual: the MCP server is the headline of the
r/LocalLLaMA post, and before 2026-09-17 it had never been driven by a real
client. These tests launch `mcp_server.py` as a subprocess exactly as an MCP
client does, complete the handshake, and call all three tools.

Requires a running backend. Marked `integration` so the macOS and Windows CI
jobs deselect it, and skipped at collection time when no backend answers, so a
developer without one sees a skip rather than a failure.

    PGVECTOR_MCP_BASE_URL   backend to test against (default http://localhost:8000)
    PGVECTOR_MCP_API_KEY    only needed if that backend enforces auth
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.slow]

# The MCP client library ships with the server's own dependency, but skip
# cleanly rather than erroring if someone has a partial environment.
pytest.importorskip("mcp", reason="the 'mcp' package is required for protocol tests")

from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SERVER = REPO_ROOT / "mcp_server.py"
BASE_URL = os.environ.get("PGVECTOR_MCP_BASE_URL", "http://localhost:8000")


def _backend_is_up() -> bool:
    """Probe /health. Any failure means skip, never fail."""
    try:
        import requests

        return requests.get(f"{BASE_URL}/health", timeout=3).status_code == 200
    except Exception:
        return False


pytestmark.append(
    pytest.mark.skipif(
        not _backend_is_up(),
        reason=f"no backend answering at {BASE_URL}; set PGVECTOR_MCP_BASE_URL",
    )
)


def _server_params() -> StdioServerParameters:
    env = os.environ.copy()
    env["PGVECTOR_MCP_BASE_URL"] = BASE_URL
    return StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER)],
        env=env,
        cwd=str(REPO_ROOT),
    )


def _payload(result):
    """Unwrap the first text content block as JSON."""
    assert result.content, "tool returned no content"
    return json.loads(result.content[0].text)


async def test_handshake_succeeds():
    """The protocol handshake completes and the server identifies itself.

    This is the check that catches the whole class of "the server no longer
    speaks MCP" failures — including the classic one, a stray print() or log
    handler writing to stdout, which is the protocol channel under stdio.
    """
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.serverInfo.name == "PGVectorRAGIndexer"

            # The server must announce OUR version. Before 2026-09-17 it
            # reported the MCP SDK's version, because FastMCP leaves the field
            # unset and the SDK falls back to its own — so a client saw 1.25.0
            # beside a product at 2.17.2.
            expected = (Path(__file__).resolve().parent.parent / "VERSION").read_text().strip()
            assert init.serverInfo.version == expected, (
                f"server announced {init.serverInfo.version!r}, expected {expected!r}"
            )


async def test_advertises_exactly_the_three_tools():
    """The tool surface is the public contract an agent binds to.

    Renaming or dropping one silently breaks every configured client, and
    nothing else in the suite would notice.
    """
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            names = sorted(t.name for t in (await session.list_tools()).tools)
    assert names == ["index_document", "list_documents", "search_documents"]


async def test_search_documents_returns_results_from_the_live_index():
    """A real query, through the protocol, against a real index.

    Asserts on structure rather than content: the backend under test is
    whatever the developer has running, frequently a personal archive, so the
    test must never depend on — or surface — what is in it.
    """
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(
                "search_documents", {"query": "policy", "top_k": 3}
            )

    assert not result.isError
    body = _payload(result)
    assert "error" not in body, body.get("error")
    hits = body.get("results", [])
    assert isinstance(hits, list)
    if hits:  # an empty index is a legitimate state, not a failure
        assert len(hits) <= 3
        assert "source_uri" in hits[0] or "document_id" in hits[0]


async def test_list_documents_returns_a_list():
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("list_documents", {"limit": 3})

    assert not result.isError
    body = _payload(result)
    assert "error" not in body, body.get("error")
    assert isinstance(body.get("documents", body.get("results", [])), list)


async def test_index_document_reports_a_missing_file_as_a_clean_error():
    """Failures must come back as a structured result, not a crashed server.

    An MCP tool that raises through the transport takes the session with it;
    the agent loses every subsequent call, not just this one.
    """
    async with stdio_client(_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(
                "index_document", {"path": "/nonexistent/definitely-not-here.txt"}
            )
            body = _payload(result)
            assert body.get("error"), f"expected a reported error, got {body}"

            # The session must still be usable afterwards.
            follow_up = await session.call_tool("list_documents", {"limit": 1})
            assert not follow_up.isError
