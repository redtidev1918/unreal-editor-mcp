# Unreal Editor MCP

Find the Unreal Editor, choose an MCP provider, and connect to the project you want.

[Docs](https://redtidev1918.github.io/unreal-editor-mcp/en/) · [Downloads](https://github.com/redtidev1918/unreal-editor-mcp/releases) · [简体中文](README.md)

## Install

Unzip the source release and install the dependencies from its directory. Have an Unreal project and a compatible editor plugin ready.

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
```

## Usage

```powershell
& $py scripts/discover.py --project .\MyGame.uproject
& $py scripts/connect.py --project .\MyGame.uproject --capability editor --dry-run --no-register --json
```

Use your actual project path. The dry run shows the connection plan and the first step that needs attention. [Connection guide](https://redtidev1918.github.io/unreal-editor-mcp/en/QUICKSTART.html)

## Compatibility

**Windows x64 · Python 3.11+ · MIT**

Local, read-only tool discovery in this public preview was tested on one workstation running UE 5.8.4. See the [provider matrix](https://redtidev1918.github.io/unreal-editor-mcp/en/Reference/PROVIDERS.html) for plugin capabilities.

For native tests or project storage audits, use [UEAgentDevKit](https://github.com/redtidev1918/UEAgentDevKit). [MIT license](LICENSE)
