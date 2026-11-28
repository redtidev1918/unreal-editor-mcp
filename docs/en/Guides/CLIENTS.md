# Client configuration and plugin activation

After preflight, use `connect.py --no-register` to verify the service first. A live connection can start an editor and `--auto-enable` can edit the project descriptor. Use `enable_plugins.py --project path --plugin name` for an independent preview. Use `--apply` once approved and keep its restore manifest.

Set `$endpoint` to the verified endpoint before previewing an explicit JSON configuration.

```powershell
& $py scripts/register_client.py --client json --config .mcp.json --name my-game --url $endpoint --dry-run --json
```

See [CLI](/en/Reference/CLI.md) for client options. File-based clients normally need a reload. Verify registration and active session tool calls separately.
