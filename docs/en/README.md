---
layout: home
pageClass: command-home-page
landing:
  name: "Unreal Editor MCP"
  status: "Public Preview / v0.1.0"
  title: "MCP tools for Unreal Editor"
  description: "Find a local editor, choose a provider, and connect to the intended project."
  start: "Quick start"
  startUrl: "/en/QUICKSTART.html"
  repository: "https://github.com/redtidev1918/unreal-editor-mcp"
  copy: "Copy install command"
  copied: "Copied"
  copyCommand: "python -m pip install -r requirements.txt"
  terminal: [{"command":"python -m pip install -r requirements.txt"},{"command":"python scripts/routing.py --engine 5.8.4 --capability blueprint","output":"…\n\"selected\": \"nwiro\"\n…"}]
  commands: [{"name":"Discover","description":"Find the engine, editor process, and listener.","command":"python scripts/discover.py","link":"/en/Guides/DISCOVERY.html"},{"name":"Route","description":"Find a provider for your engine and capability.","command":"python scripts/routing.py","link":"/en/Reference/PROVIDERS.html"},{"name":"Connect","description":"Preview a connection and find the first blocking step.","command":"python scripts/connect.py --dry-run","link":"/en/QUICKSTART.html"}]
  platform: "Windows x64 · Python 3.11+ · MIT"
  related: {"name":"UEAgentDevKit","link":"https://redtidev1918.github.io/UEAgentDevKit/en/"}
---

<CommandHome />
