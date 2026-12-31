"""Optional MCP stdio example using the upstream Python SDK."""
from datetime import timedelta
import asyncio
import argparse
import sys

from .engine import Tool, checked
from .knowledge import SqliteKnowledge
from .workflows import KNOWLEDGE_DOCS

ARGUMENTS = {"question": "text"}
RETURNS = {"documents": "array", "found": "boolean"}
NAME = "reference_policy_search"


def serve(path):
    from mcp.server.fastmcp import FastMCP
    from typing_extensions import TypedDict

    class Result(TypedDict):
        documents: list[dict[str, str]]
        found: bool

    store = SqliteKnowledge(path)
    store.replace("example", KNOWLEDGE_DOCS)
    server = FastMCP("modelmm-reference", log_level="WARNING")

    @server.tool(name=NAME)
    def search(question: str) -> Result:
        """Read from the bundled reference policy corpus."""
        checked({"question": question}, ARGUMENTS)
        docs = store.search("example", question)
        return {"documents": [{"id": doc.id, "text": doc.text} for doc in docs], "found": bool(docs)}

    server.run(transport="stdio")


def registered_tool(path, allowlisted=NAME):
    if allowlisted != NAME:
        raise ValueError("Only the bundled read-only policy tool is authorized")

    async def invoke(arguments):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        parameters = StdioServerParameters(command=sys.executable,
                                           args=["-m", __name__, "server", str(path)])
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=5)) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                tool = next((item for item in tools if item.name == allowlisted), None)
                if tool is None or tool.inputSchema.get("type") != "object":
                    raise ValueError("Expected allowlisted MCP tool was not discovered")
                if set(tool.inputSchema.get("properties", {})) != set(ARGUMENTS):
                    raise ValueError("Discovered MCP schema differs from the configured contract")
                result = await session.call_tool(allowlisted, arguments=arguments)
                if result.isError:
                    raise ValueError("MCP tool returned an error")
                return checked(result.structuredContent, RETURNS)

    def handler(args, _request):
        return asyncio.run(invoke(checked(args, ARGUMENTS)))

    return Tool("mcp-stdio-1", ARGUMENTS, RETURNS, handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["server"])
    parser.add_argument("path")
    args = parser.parse_args()
    serve(args.path)


if __name__ == "__main__":
    main()
