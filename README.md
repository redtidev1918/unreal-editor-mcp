# Unreal Editor MCP

为 Unreal Editor 查找匹配工程和引擎的 MCP 提供方。先核对工程、Editor 进程及监听端口，再按所需能力连接。

**公开预览版 · Windows x64 · Python 3.11+ · MIT**

[文档](https://redtidev1918.github.io/unreal-editor-mcp/) · [安装与首次预检](https://redtidev1918.github.io/unreal-editor-mcp/QUICKSTART.html) · [GitHub Releases](https://github.com/redtidev1918/unreal-editor-mcp/releases) · [English](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/README.en.md)

## 首次连接

解压 Release 源码 ZIP，准备已有 UE 工程和匹配的插件。替换示例工程文件名。

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py scripts/discover.py --project .\MyGame.uproject
& $py scripts/connect.py --project .\MyGame.uproject --capability editor --dry-run --no-register --json
```

[提供方兼容性](https://redtidev1918.github.io/unreal-editor-mcp/Reference/PROVIDERS.html)按精确引擎版本说明证据范围。[连接原理](https://redtidev1918.github.io/unreal-editor-mcp/Architecture/CONNECTION.html)解释为什么端点握手与工程身份需要分别验证。对于运行原生测试、读取报告或管理工程占用，请使用 [UEAgentDevKit](https://redtidev1918.github.io/UEAgentDevKit/)。

公开预览版的只读发现实测覆盖一台 Windows x64 工作站上的 UE 5.8.4。独立 UE 工作站和提供方写入仍待验收。插件和引擎需另行安装。

[Agent 指南](https://redtidev1918.github.io/unreal-editor-mcp/Agent/GETTING_STARTED.html) · [MIT](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/LICENSE) · [第三方声明](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/THIRD_PARTY.md)
