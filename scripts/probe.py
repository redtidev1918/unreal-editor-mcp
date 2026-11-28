"""Discover MCP tools and optionally read the Epic editor viewport camera."""
import argparse
import asyncio
import json
import os
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client


def bearer_token(args):
    """Read a Bearer token from a file or environment variable; never print it."""
    if args.bearer_token_file:
        token = Path(args.bearer_token_file).read_text(encoding="utf-8-sig").strip()
    elif args.bearer_token_env:
        token = os.environ.get(args.bearer_token_env, "").strip()
    else:
        return None
    if not token:
        raise SystemExit("Bearer token source is empty; refusing to send an unauthenticated probe")
    return token


def http_headers(args):
    token = bearer_token(args)
    if not token:
        return None
    # Some gateways require an exact "Bearer <token>" prefix; others reject it.
    prefix = "" if args.bearer_raw else "Bearer "
    return {"Authorization": f"{prefix}{token}"}



async def read_epic_camera(session):
    group = "EditorToolset.EditorAppToolset"
    camera = "GetCameraTransform"

    async def query(name, arguments):
        result = await session.call_tool(name, arguments)
        if result.isError:
            raise RuntimeError(f"{name}: {result.content}")
        return "\n".join(item.text for item in result.content if item.type == "text")

    groups = await query("list_toolsets", {})
    if group not in groups:
        raise RuntimeError(f"Editor did not advertise {group}")
    description = json.loads(await query("describe_toolset", {"toolset_name": group}))
    if not any(tool["name"].split(".")[-1] == camera for tool in description["tools"]):
        raise RuntimeError(f"{group} did not advertise {camera}")
    response = await query("call_tool", {"toolset_name": group, "tool_name": camera, "arguments": {}})
    transform = json.loads(response).get("returnValue")
    if not isinstance(transform, dict) or not {"location", "rotation", "scale"} <= transform.keys():
        raise RuntimeError(f"Unexpected camera result: {response}")
    print(json.dumps({camera: transform}))


async def probe(args):
    if args.transport == "http":
        transport = streamablehttp_client(args.endpoint, headers=http_headers(args))
    else:
        transport = stdio_client(StdioServerParameters(command=args.endpoint, args=args.arguments))
    async with transport as streams:
        async with ClientSession(*streams[:2]) as session:
            info = await session.initialize()
            records = [{"serverInfo": info.serverInfo.model_dump()}]
            print(json.dumps(info.serverInfo.model_dump(), ensure_ascii=False))
            cursor = None
            while True:
                page = await session.list_tools(cursor=cursor)
                for tool in page.tools:
                    record = {"name": tool.name, "inputSchema": tool.inputSchema}
                    records.append(record)
                    print(json.dumps(record, ensure_ascii=False))
                cursor = page.nextCursor
                if not cursor:
                    break
            if args.out:
                # Evidence capture: one JSON object per line, no credentials.
                with open(args.out, "w", encoding="utf-8") as stream:
                    for record in records:
                        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            if args.epic_camera:
                await read_epic_camera(session)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--epic-camera", action="store_true", help="read the Epic HTTP editor viewport after discovery")
    parser.add_argument("--bearer-token-file", help="file holding a Bearer token for an authenticated HTTP endpoint")
    parser.add_argument("--bearer-token-env", help="environment variable holding a Bearer token")
    parser.add_argument("--bearer-raw", action="store_true",
                        help="send the token without the 'Bearer ' prefix (provider-specific)")
    parser.add_argument("--out", help="also write the serverInfo and tool list as JSONL here")
    parser.add_argument("transport", choices=["http", "stdio"])
    parser.add_argument("endpoint", help="URL or stdio executable")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.epic_camera and args.transport != "http":
        parser.error("--epic-camera requires the http transport")
    if args.transport == "http" and args.arguments:
        parser.error("HTTP mode takes a single URL")
    if args.transport != "http" and (args.bearer_token_file or args.bearer_token_env):
        parser.error("Bearer options apply to the http transport only")
    if args.bearer_token_file and args.bearer_token_env:
        parser.error("Pass either --bearer-token-file or --bearer-token-env, not both")
    asyncio.run(asyncio.wait_for(probe(args), timeout=30))
