# 蓝图连接教程

先完成 [首次预检](/QUICKSTART.md)。确认所选版本的 Blueprint 路由及相应插件。下面第一条可离线查询，第二条会连接或启动正确的 Editor，跳过客户端登记。

```powershell
& $py scripts/routing.py --engine 5.8.4 --capability blueprint
& $py scripts/connect.py --project .\MyGame.uproject --capability blueprint --no-register --json
```

在 JSON 核对 `identity.verified`、PID、工程路径和工具列表。再用该提供方支持的只读蓝图调用核对已知资产。连接成功只能证明连接链路，资产级结果由工具实读证明。
