# Blueprint connection tutorial

Complete [preflight](/en/QUICKSTART.md) first and confirm a Blueprint route and its plugin for your engine version. The first command queries the matrix offline. The second connects or starts the editor and skips client registration.

```powershell
& $py scripts/routing.py --engine 5.8.4 --capability blueprint
& $py scripts/connect.py --project .\MyGame.uproject --capability blueprint --no-register --json
```

Check `identity.verified`, PID, project path and tool discovery in JSON. Use a supported read-only Blueprint operation on a known asset to validate the asset-level outcome.
