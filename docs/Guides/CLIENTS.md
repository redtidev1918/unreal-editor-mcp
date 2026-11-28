# 客户端配置与插件启用

连接预检后，先用 `connect.py --no-register` 验证服务。完整连接可能启动编辑器，`--auto-enable` 可以修改 `.uproject`。若要独立审阅插件改动，使用 `enable_plugins.py --project 路径 --plugin 插件名` 预览，确认后使用 `--apply`。保留恢复清单。

下面预览显式 JSON 配置。先把 `$endpoint` 设置为已识别的实际端点。

```powershell
& $py scripts/register_client.py --client json --config .mcp.json --name my-game --url $endpoint --dry-run --json
```

可选客户端参数见 [CLI](/Reference/CLI.md)。文件型客户端通常需重载配置，登记完成与当前会话成功调用分别验收。
