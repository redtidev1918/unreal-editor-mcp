# Agent safety and verification

Use the public [SKILL.md](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/SKILL.md) for the routing workflow. Install it in the client’s supported Skills location or provide it in the session, then reload and verify discovery.

1. Supply the full project path and desired capability. Use discovery and dry-run to inspect the exact version and candidates.
2. A live connection may start a process. Plugin activation and client registration write files. Follow the authorized scope and inspect the first failed stage in JSON.
3. Verify editor PID, listener ownership and tool discovery. Read a known asset first. If an edit is authorized, read back the result.

Keep Bearer values out of logs and issues. Token files can feed client registration, so protect local client configuration. Keep editor control endpoints on loopback.
