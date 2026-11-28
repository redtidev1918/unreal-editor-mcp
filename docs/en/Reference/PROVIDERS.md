# Provider compatibility

| Workstation evidence in the matrix | Providers |
| --- | --- |
| UE 5.4.4 | PinWright, BlueprintMCP |
| UE 5.8.4 | Monolith, NWiro, Epic MCP, GeneralBlueprint, UMG MCP |

This table summarizes historical entries in [`capabilities.json`](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/capabilities.json). Transports, capability results and limits vary by provider. Use the exact engine version. Automatic connection requires a verified route, and explicitly choosing a provider still checks the route.

The public preview was validated with read-only tool discovery on one Windows x64 UE 5.8.4 workstation and hosted Windows CI without UE. Validate independent workstations, provider writes and other patch versions separately.
