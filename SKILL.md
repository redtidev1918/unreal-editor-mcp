---
name: unreal-editor-mcp
description: Discover an installed Unreal Editor MCP provider on Windows and verify its target project and reported tools.
---

Get the exact target `.uproject` and use `scripts/discover.py --project <path>`. Verify the engine build, editor PID and provider endpoint. Run `scripts/connect.py --project <path> --capability <capability> --dry-run --no-register --json` for a read-only preview. Use the current tool schema and read a known asset only after identifying the target project. Report editor ownership, MCP handshake and client registration separately. Obtain authorization before enabling plugins or issuing editor writes.
