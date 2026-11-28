# CLI and output

| Command | Options and output |
| --- | --- |
| `discover.py` | `--project` and optional `--engine`. JSON project, plugins and service candidates |
| `routing.py` | `--engine`, optional `--capability` and `--matrix`. Selected route, candidates and evidence gaps |
| `connect.py` | `--project`, `--engine`, `--capability`, `--provider`, `--client`, `--name`, `--timeout`, `--auto-enable`, `--dry-run`, `--no-register`, `--json` |
| `probe.py` | `http URL` or `stdio EXE ...`. Put options such as `--out` for JSONL and `--epic-camera` for a supported HTTP viewport read before the positional arguments |
| `register_client.py` | `--url`, `--client auto/dsh/claude/antigravity/json/codex`, optional `--config`, `--dry-run` and `--json` |
| `launch_editor.py`, `enable_plugins.py` | Run launch or plugin activation separately. See each script’s `--help` for arguments and effects |

`connect.py --json` reports `ok`, `stages` and the first blocking stage. Exit code 0 means success, 1 means a connection failure, and argparse uses 2 for invalid arguments. A successful dry run covers planning only.
