"""Expose the existing scalar MCP endpoint to all sessions. No service is launched here."""

from fd6_search import client
from fd6_search import retrieve as original_retrieve

from .scheduler import current

__all__ = ["client", "retrieve"]


async def retrieve(connection, query):
    return await current().scalar("mcp", lambda: original_retrieve(connection, query))
