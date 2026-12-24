"""Synchronous web and evaluation adapter to the same authenticated MCP endpoint."""

import asyncio
import os
from contextvars import ContextVar
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import text

from app.identity import digest, issue

session_digest = ContextVar("session_digest", default=None)


async def request(url, token, tool, arguments):
    headers = {"Authorization": "Bearer " + token}
    async with asyncio.timeout(15):
        async with httpx.AsyncClient(headers=headers, timeout=10, trust_env=False) as http:
            async with streamable_http_client(url, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return await session.call_tool(tool, arguments)


def invoke(db, owner, tool, **arguments):
    url = os.getenv("MCP_BASE_URL", "http://127.0.0.1:8000/mcp")
    endpoint = urlsplit(url)
    if endpoint.scheme != "https" and not (
        endpoint.scheme == "http" and endpoint.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("MCP_UNAVAILABLE")

    # Release the connection before the HTTP call, which needs its own pool slot.
    parent = session_digest.get()
    with db.begin() as conn:
        if parent and not conn.scalar(text("""
            SELECT 1 FROM genie.sessions WHERE digest=:parent AND scope='web'
            AND owner=:owner AND expires_at > clock_timestamp() FOR SHARE
        """), {"parent": parent, "owner": owner}):
            raise ValueError("UNAUTHORIZED")
        token = issue(conn, owner, "internal", parent=parent)
        key = {"digest": digest(token)}
        conn.execute(text("""
            UPDATE genie.sessions SET expires_at=clock_timestamp() + interval '60 seconds'
            WHERE digest=:digest
        """), key)
    try:
        result = asyncio.run(request(url, token, tool, arguments))
    except Exception:
        raise ValueError("MCP_UNAVAILABLE") from None
    finally:
        with db.begin() as conn:
            conn.execute(text("DELETE FROM genie.sessions WHERE digest=:digest"), key)
    if result.isError:
        raise ValueError((result.structuredContent or {}).get("code", "MCP_UNAVAILABLE"))
    if result.structuredContent is None:
        raise ValueError("MCP_UNAVAILABLE")
    return result.structuredContent
