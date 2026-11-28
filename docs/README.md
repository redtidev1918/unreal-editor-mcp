---
layout: home
pageClass: command-home-page
landing:
  name: "Unreal Editor MCP"
  status: "公开预览版 / v0.1.0"
  title: "Unreal Editor 的 MCP 连接工具"
  description: "发现本机编辑器、选择插件，并连接到目标工程。"
  start: "快速开始"
  startUrl: "/QUICKSTART.html"
  repository: "https://github.com/redtidev1918/unreal-editor-mcp"
  copy: "复制安装命令"
  copied: "已复制"
  copyCommand: "python -m pip install -r requirements.txt"
  terminal: [{"command":"python -m pip install -r requirements.txt"},{"command":"python scripts/routing.py --engine 5.8.4 --capability blueprint","output":"…\n\"selected\": \"nwiro\"\n…"}]
  commands: [{"name":"工程发现","description":"查找引擎、编辑器进程与监听端口。","command":"python scripts/discover.py","link":"/Guides/DISCOVERY.html"},{"name":"提供方选择","description":"按引擎版本和所需能力查询插件。","command":"python scripts/routing.py","link":"/Reference/PROVIDERS.html"},{"name":"连接预检","description":"查看连接计划和首个失败步骤。","command":"python scripts/connect.py --dry-run","link":"/QUICKSTART.html"}]
  platform: "Windows x64 · Python 3.11+ · MIT"
  related: {"name":"UEAgentDevKit","link":"https://redtidev1918.github.io/UEAgentDevKit/"}
---

<CommandHome />
