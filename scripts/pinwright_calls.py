"""Run an ordered list of PinWright dotted-method calls and record the JSONL evidence.

PinWright exposes one dynamic MCP tool (`call`) whose `method` is a dotted RPC
name such as `blueprint.decompile_ir`; this script drives that surface so a
provider can be verified without hand-written per-call scripts.

The token is read from a file or environment variable and is never recorded.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import time

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


def read_token(args):
    if args.token_file:
        token = Path(args.token_file).read_text(encoding="utf-8-sig").strip()
    elif args.token_env:
        token = os.environ.get(args.token_env, "").strip()
    else:
        return None
    if not token:
        raise SystemExit("Bearer token source is empty")
    return token


def text_of(result):
    return "\n".join(item.text for item in result.content if getattr(item, "type", "") == "text")


async def call(session, method, arguments):
    payload = {}
    if method:
        payload["method"] = method
    if arguments is not None:
        payload["args"] = arguments
    result = await session.call_tool("call", payload)
    body = text_of(result)
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        parsed = None
    return {"is_error": bool(result.isError), "text": body, "json": parsed}


async def run(args):
    steps = json.loads(Path(args.steps).read_text(encoding="utf-8-sig")) if args.steps else []
    if args.method is not None:
        steps.append({"id": args.id or args.method or "index", "method": args.method,
                      "args": json.loads(args.args) if args.args else None})
    token = read_token(args)
    headers = {"Authorization": f"Bearer {token}"} if token else None
    records = []
    async with streamablehttp_client(args.endpoint, headers=headers) as streams:
        async with ClientSession(*streams[:2]) as session:
            info = await session.initialize()
            records.append({"id": "initialize", "server": info.serverInfo.model_dump(),
                            "protocol": info.protocolVersion})
            print(json.dumps(records[-1], ensure_ascii=False))
            for step in steps:
                started = time.time()
                record = {"id": step.get("id"), "method": step.get("method"), "args": step.get("args")}
                try:
                    outcome = await call(session, step.get("method") or "", step.get("args"))
                    record.update(outcome)
                except Exception as exc:  # transport-level failure is evidence too
                    record.update({"is_error": True, "error": f"{type(exc).__name__}: {exc}"})
                record["seconds"] = round(time.time() - started, 3)
                records.append(record)
                summary = record.get("error") or (record.get("text") or "")[:400]
                print(f"[{record['id']}] isError={record['is_error']} {record['seconds']}s :: {summary}")
                if record.get("is_error") and args.stop_on_error:
                    break
    if args.out:
        with open(args.out, "w", encoding="utf-8") as stream:
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return 0 if not any(r.get("is_error") for r in records[1:]) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint")
    parser.add_argument("--token-file", help="file with the Bearer token")
    parser.add_argument("--token-env", help="environment variable with the Bearer token")
    parser.add_argument("--steps", help="JSON array of {id, method, args} steps")
    parser.add_argument("--method", help="single method to call (may be empty for the index)")
    parser.add_argument("--args", help="JSON object of arguments for --method")
    parser.add_argument("--id", help="label for --method")
    parser.add_argument("--out", help="write every request/response to this JSONL file")
    parser.add_argument("--stop-on-error", action="store_true")
    arguments = parser.parse_args()
    if arguments.token_file and arguments.token_env:
        parser.error("Pass either --token-file or --token-env, not both")
    raise SystemExit(asyncio.run(asyncio.wait_for(run(arguments), timeout=600)))
