# Discover projects and probe endpoints

Use `discover.py --project` to inspect the project, engine, editor processes and local candidates. If engine discovery fails, pass the root containing Build.version with `--engine`. Rediscover a dynamic port and confirm the listener PID belongs to that project.

For an identified HTTP endpoint, `probe.py` initializes MCP and paginates the tool list. Replace the sample port. For authenticated providers, use an existing environment variable or `--bearer-token-file`. Choose the command that matches the provider.

```powershell
$endpoint = 'http://127.0.0.1:8765/mcp'
& $py scripts/probe.py http $endpoint
& $py scripts/probe.py --bearer-token-env UE_MCP_TOKEN http $endpoint
```

Direct probing verifies the endpoint and advertised tools. Check editor project identity separately.
