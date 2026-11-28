# Connection pipeline and source guide


```text
.uproject → engine Build.version → capability + provider matrix
  → installed plugin → matching Editor process and loopback listener
  → MCP initialize and tools/list → optional client registration
```

Start with `connect` and `select_candidate` in [`scripts/connect.py`](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/scripts/connect.py), then `route` in [`scripts/routing.py`](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/scripts/routing.py), [`scripts/discover.py`](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/scripts/discover.py) and [`scripts/launch_editor.py`](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/scripts/launch_editor.py). [`scripts/probe.py`](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/scripts/probe.py) initializes MCP and reads the tool list. Read [`tests/test_connect.py`](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/tests/test_connect.py) for early failures and dry-run coverage.

When projects run side by side, an MCP handshake identifies a service. Live connection also checks the full `.uproject` path, listener PID and engine version. Use [UEAgentDevKit](https://redtidev1918.github.io/UEAgentDevKit/en/) for native tests and report validation.
