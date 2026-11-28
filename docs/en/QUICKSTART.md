# Installation and first preflight

Unzip the [source release](/en/download.md) or clone the repository. You need Windows, Python 3.11+, Unreal Engine, and a plugin that supports your project.

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
```

Replace `MyGame.uproject` with your project’s path and run read-only discovery and preflight.

```powershell
& $py scripts/discover.py --project .\MyGame.uproject
& $py scripts/routing.py --engine 5.8.4 --capability editor
& $py scripts/connect.py --project .\MyGame.uproject --capability editor --dry-run --no-register --json
```

A report with `dry_run: true` is a plan. If the plugin is disabled, inspect the `plugin` stage. Upgrade with a new ZIP. Project and client settings have their own lifecycle.
