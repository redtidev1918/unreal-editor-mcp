# 安装与首次预检

从 [下载页](/download.md) 取得源码 ZIP 并解压，或克隆公开仓库。准备 Windows、Python 3.11+、UE 以及和工程匹配的独立插件。MCP 路由工具通过 Python 脚本使用。

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
```

把 `MyGame.uproject` 换成实际路径，再运行只读发现与连接预检。

```powershell
& $py scripts/discover.py --project .\MyGame.uproject
& $py scripts/routing.py --engine 5.8.4 --capability editor
& $py scripts/connect.py --project .\MyGame.uproject --capability editor --dry-run --no-register --json
```

预检报告中的 `dry_run: true` 表示只审阅方案。若插件未启用，查看 `plugin` 阶段。用新 ZIP 更新工具，项目与客户端配置需要各自管理。
