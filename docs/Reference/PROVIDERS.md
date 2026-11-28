# 提供方兼容性

| 矩阵中的本机证据版本 | 提供方 |
| --- | --- |
| UE 5.4.4 | PinWright、BlueprintMCP |
| UE 5.8.4 | Monolith、NWiro、Epic MCP、GeneralBlueprint、UMG MCP |

表格概括了 [`capabilities.json`](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/capabilities.json) 的历史证据。每个提供方的传输、测试能力和限制不同。矩阵接受精确引擎版本，自动连接还要求能力存在已验证路由，手选提供方也受此检查。

此公开预览版验证包括 Windows x64 工作站上的 UE 5.8.4 本地只读工具发现，以及无 UE 的 Windows CI。其他机器、Provider 写入和不同补丁版需分别验收。
