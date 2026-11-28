# Unreal Editor MCP

Find an MCP provider for your Unreal project and engine. Confirm the project, editor process and listener, then connect for the capability you need.

**Public Preview · Windows x64 · Python 3.11+ · MIT**

[Docs](https://redtidev1918.github.io/unreal-editor-mcp/en/) · [Installation and first preflight](https://redtidev1918.github.io/unreal-editor-mcp/en/QUICKSTART.html) · [GitHub Releases](https://github.com/redtidev1918/unreal-editor-mcp/releases) · [简体中文](README.md)

## First connection

Extract the GitHub Release source ZIP and prepare an existing UE project and compatible plugin. Replace the example project filename.

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py scripts/discover.py --project .\MyGame.uproject
& $py scripts/connect.py --project .\MyGame.uproject --capability editor --dry-run --no-register --json
```

[Provider compatibility](https://redtidev1918.github.io/unreal-editor-mcp/en/Reference/PROVIDERS.html) explains the evidence for each exact engine version. The [connection pipeline](https://redtidev1918.github.io/unreal-editor-mcp/en/Architecture/CONNECTION.html) explains why endpoint handshake and project identity need separate checks. For native tests, report validation and project storage, use [UEAgentDevKit](https://redtidev1918.github.io/UEAgentDevKit/en/).

Read-only discovery for this preview was verified on one Windows x64 workstation with UE 5.8.4. Independent UE workstations and provider writes still need validation. Install the engine and provider separately.

[Agent guide](https://redtidev1918.github.io/unreal-editor-mcp/en/Agent/GETTING_STARTED.html) · [MIT](LICENSE) · [Third-party notices](THIRD_PARTY.md)
