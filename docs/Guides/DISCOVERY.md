# 工程发现与端点探测

用 `discover.py --project` 查看工程、引擎、Editor 进程与本地候选服务。引擎自动定位失败时，用 `--engine` 指向能读到 Build.version 的安装目录。遇到动态端口时重新发现，并确认监听 PID 属于该工程。

对已确认的 HTTP 地址，`probe.py` 初始化 MCP 并遍历工具列表。把示例端口换成实际地址。有 Bearer 认证时使用已设置的环境变量或 `--bearer-token-file`。两条命令按提供方实际情况选一条。

```powershell
$endpoint = 'http://127.0.0.1:8765/mcp'
& $py scripts/probe.py http $endpoint
& $py scripts/probe.py --bearer-token-env UE_MCP_TOKEN http $endpoint
```

直接探测验证端点和工具列表。它需要单独的工程身份核对。
