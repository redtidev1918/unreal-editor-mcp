# Unreal Editor MCP

A Windows connection and capability router for already installed Unreal Editor MCP providers. It discovers the selected project, checks the engine and editor process, and probes provider tools through the MCP SDK. Provider-specific write operations depend on the installed plugin.

Use Python 3.11 or newer and an independently installed Unreal Engine and provider.

```powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt
& $python scripts/discover.py --project 'C:\path\to\YourGame.uproject'
& $python scripts/connect.py --project 'C:\path\to\YourGame.uproject' --capability editor --dry-run --no-register --json
```

Start with the read-only check. Use an explicit provider if the discovered services are ambiguous. A successful connection requires the expected project, listener and MCP tools. Provider registration and enabling plugins are separate operations. Review them before changing a project or client configuration.

For direct diagnosis of a known provider, run `python scripts/probe.py --help`. For an authenticated provider, use its supported token-file source and keep that file local. The published source includes connection scripts only. No Unreal Engine, provider plugin, commercial asset, token or workstation evidence is bundled.

[中文说明](README.zh-CN.md) · [Third-party notices](THIRD_PARTY.md)

## Public Preview support matrix

| Environment | Verified scope |
| --- | --- |
| One Windows x64 workstation, UE 5.8.4, Python 3.14.7 | Read-only loopback tool discovery against an installed provider |
| Hosted Windows CI, Python 3.11, without Unreal Engine | Python checks and Source ZIP checks |

Provider-specific write operations, other engine versions, and independent UE workstations have not been validated.
