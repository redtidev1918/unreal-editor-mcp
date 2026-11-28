# CLI 与输出

| 命令 | 参数及输出 |
| --- | --- |
| `discover.py` | `--project`，可选 `--engine`。JSON 工程、插件和服务候选 |
| `routing.py` | `--engine`、可选 `--capability`、`--matrix`。选中、候选与缺失证据 |
| `connect.py` | `--project`、`--engine`、`--capability`、`--provider`、`--client`、`--name`、`--timeout`、`--auto-enable`、`--dry-run`、`--no-register`、`--json` |
| `probe.py` | `http URL` 或 `stdio EXE ...`。可在位置参数之前用 `--out` 写 JSONL，用 `--epic-camera` 读支持的 HTTP 视口相机 |
| `register_client.py` | `--url`，`--client auto/dsh/claude/antigravity/json/codex`，可用 `--config`、`--dry-run` 和 `--json` |
| `launch_editor.py`、`enable_plugins.py` | 单独启动或启用插件。运行各自的 `--help` 检查参数与副作用 |

`connect.py --json` 返回 `ok`、`stages` 和首个阻塞阶段。成功返回 0，连接失败返回 1，参数解析错误由 argparse 返回 2。预检的成功只覆盖计划阶段。
