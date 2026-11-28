# Unreal Editor MCP

发现 Unreal Editor、选择 MCP 提供方，并连接到目标工程。

[文档](https://redtidev1918.github.io/unreal-editor-mcp/) · [下载](https://github.com/redtidev1918/unreal-editor-mcp/releases) · [English](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/README.en.md)

## 安装

解压源码 ZIP 后，在源码目录中安装依赖。准备 UE 工程及兼容的编辑器插件。

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
```

## 使用

```powershell
& $py scripts/discover.py --project .\MyGame.uproject
& $py scripts/connect.py --project .\MyGame.uproject --capability editor --dry-run --no-register --json
```

将工程路径换成实际值。预检显示连接计划，也会指出哪个步骤需要先处理。[连接指南](https://redtidev1918.github.io/unreal-editor-mcp/QUICKSTART.html)

## 兼容性

**Windows x64 · Python 3.11+ · MIT**

公开预览版已在单台工作站验证 UE 5.8.4 的本地只读工具发现。各插件支持的能力见[提供方矩阵](https://redtidev1918.github.io/unreal-editor-mcp/Reference/PROVIDERS.html)。

需要运行原生测试或检查工程占用时，使用 [UEAgentDevKit](https://github.com/redtidev1918/UEAgentDevKit)。[MIT 许可证](https://github.com/redtidev1918/unreal-editor-mcp/blob/main/LICENSE)
