"""Register (or reuse) one MCP server entry in a local Agent host config.

Registration is not proof that the current Agent can call the tools: file-based
hosts apply config at reload. The report says which of the two was verified.

Supported hosts: DSH profile patch (cordis.patch.yml), mcpServers JSON
(Antigravity / Gemini config, Claude project .mcp.json), Codex CLI when present,
plus an explicit --config JSON file. Unknown hosts are reported, never guessed.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

HOME = Path.home()
DSH_ID = "ue-mcp"
TOKEN_RE = re.compile(r"Bearer\s+\S+")


def redact(value):
    return TOKEN_RE.sub("Bearer <redacted>", str(value))


def entry_name(provider, project=None, engine_minor=None):
    """Keep each project's default alias stable across editor restarts."""
    parts = [str(provider or "ue").lower()]
    if engine_minor:
        parts.append(str(engine_minor).replace(".", ""))
    base = re.sub(r"[^A-Za-z0-9_-]", "-", "-".join(parts))[:32]
    if project:
        identity = os.path.normcase(str(Path(project).resolve()))
        # Previously verified short aliases may be retained per machine.
        aliases = HOME / ".unreal-editor-mcp" / "aliases.json"
        if aliases.is_file():
            owners = json.loads(aliases.read_text(encoding="utf-8-sig"))
            if owners.get(base) == identity:
                return base
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]
        return f"{base[:19]}-{digest}"
    return base


def bearer(token_file=None, token_env=None):
    if token_file:
        try:
            token = Path(token_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise ValueError(f"Cannot read token file {token_file}: {exc}") from exc
        if not token:
            raise ValueError(f"Token file {token_file} is empty")
        return token
    if token_env:
        token = os.environ.get(token_env, "").strip()
        if not token:
            raise ValueError(f"Environment variable {token_env} is empty")
        return token
    return None


def endpoint(args):
    url = args.url
    token = bearer(args.token_file, args.token_env)
    entry = {"url": url}
    if token:
        entry["headers"] = {"Authorization": f"Bearer {token}"} if not args.bearer_raw \
            else {"Authorization": token}
    return entry


# ---------------------------------------------------------------- DSH patch

def _split_block(lines, insert_index):
    """Return (entry_indent, start, end) of the `- insert:` list body."""
    indent = None
    for line in lines[insert_index + 1:]:
        match = re.match(r"^(\s+)- ", line)
        if match:
            indent = match.group(1)
            break
        if line.strip() and not line.startswith((" ", "\t")):
            break
    end = len(lines)
    for index in range(insert_index + 1, len(lines)):
        if re.match(r"^- ", lines[index]):
            end = index
            break
    return indent or "    ", insert_index + 1, end


def _entry_spans(lines, indent, start, end):
    spans, current = [], None
    for index in range(start, end):
        if lines[index].startswith(indent + "- "):
            if current is not None:
                spans.append((current, index))
            current = index
    if current is not None:
        spans.append((current, end))
    return spans


def dsh_render(entry, indent):
    token = (entry.get("headers") or {}).get("Authorization")
    pad = indent
    body = [f"{pad}- id: {entry['id']}",
            f'{pad}  name: "@deepseek-ai/dsh-mcp-client"',
            f"{pad}  config:",
            f"{pad}    serverName: {entry['serverName']}",
            f"{pad}    transport: {entry['transport']}",
            f"{pad}    url: {entry['url']}"]
    if token:
        body += [f"{pad}    headers:", f'{pad}      Authorization: "{token}"']
    body += [f"{pad}    failOnStartupError: false",
             f"{pad}    toolCallTimeoutMs: 120000",
             f"{pad}    reconnect:",
             f"{pad}      enabled: true",
             f"{pad}      initialDelayMs: 1000",
             f"{pad}      maxDelayMs: 30000",
             f"{pad}      maxAttempts: 10"]
    return body


def dsh_upsert(text, entry):
    """Insert/replace one entry inside the top-level `- insert:` list."""
    lines = text.splitlines()
    insert_index = next((i for i, line in enumerate(lines)
                         if re.match(r"^- insert:\s*$", line)), None)
    if insert_index is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines += ["- insert:"] + dsh_render(entry, "    ")
        return "\n".join(lines) + "\n", "created"
    indent, start, end = _split_block(lines, insert_index)
    if not lines[start:end]:
        lines[start:start] = dsh_render(entry, indent)
        return "\n".join(lines) + "\n", "created"
    for first, last in _entry_spans(lines, indent, start, end):
        block = "\n".join(lines[first:last])
        if re.search(r"^\s+serverName:\s*" + re.escape(entry["serverName"]) + r"\s*$",
                     block, re.M):
            old_url = re.search(r"^\s+url:\s*(\S+)\s*$", block, re.M)
            old_auth = re.search(r'^\s+Authorization:\s*"?([^"\n]+)"?\s*$', block, re.M)
            new_auth = (entry.get("headers") or {}).get("Authorization")
            if old_url and old_url.group(1) == entry["url"] and \
                    (old_auth.group(1) if old_auth else None) == new_auth:
                return text, "reused"
            lines[first:last] = dsh_render(entry, indent)
            return "\n".join(lines) + "\n", "updated"
    tail = end
    while tail > start and not lines[tail - 1].strip():
        tail -= 1
    lines[tail:tail] = dsh_render(entry, indent)
    return "\n".join(lines) + "\n", "created"


# ---------------------------------------------------------------- JSON config

def json_upsert(text, name, entry):
    data = json.loads(text.lstrip("\ufeff")) if text.strip() else {}
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError("mcpServers is not an object")
    current = servers.get(name)
    if current is not None:
        if {k: current.get(k) for k in ("url", "headers")} == \
                {k: entry.get(k) for k in ("url", "headers")}:
            return text, "reused"
        servers[name] = entry
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n", "updated"
    servers[name] = entry
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n", "created"


# ---------------------------------------------------------------- hosts

def dsh_config(args):
    if args.config:
        return Path(args.config)
    profile = args.profile or os.environ.get("DSH_PROFILE", "desktop")
    return HOME / ".dsh" / "profiles" / profile / "cordis.patch.yml"


def antigravity_config(args):
    return Path(args.config) if args.config else HOME / ".gemini/config/mcp_config.json"


def claude_config(args):
    if args.config:
        return Path(args.config)
    project = Path(args.project).resolve().parent if args.project else Path.cwd()
    return project / ".mcp.json"


def codex_config(args):
    return Path(args.config) if args.config else HOME / ".codex/config.toml"


def detect(args):
    found = []
    if dsh_config(args).is_file():
        found.append("dsh")
    if shutil.which("claude"):
        found.append("claude")
    if antigravity_config(args).is_file():
        found.append("antigravity")
    if shutil.which("codex"):
        found.append("codex")
    return found


def write_checked(path, text, previous):
    path.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if previous is not None:
        backup = path.with_suffix(path.suffix + ".bak-" +
                                  datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        backup.write_text(previous, encoding="utf-8")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
    return backup


def register_dsh(args, name, base):
    path = dsh_config(args)
    previous = path.read_text(encoding="utf-8") if path.is_file() else None
    if previous is None:
        raise ValueError(f"DSH patch file not found: {path}")
    entry = {"id": f"{DSH_ID}-{name}", "serverName": name, "transport": "streamable-http",
             **base}
    text, action = dsh_upsert(previous, entry)
    if action != "reused":
        backup = write_checked(path, text, previous)
    else:
        backup = None
    ok = entry["serverName"] in path.read_text(encoding="utf-8") and \
        entry["url"] in path.read_text(encoding="utf-8")
    return {"host": "dsh", "path": str(path), "action": action,
            "backup": str(backup) if backup else None, "verified": ok,
            "applies": "下一次 profile 加载/重启 Harness 后工具才出现",
            "entry": {"serverName": name, "url": entry["url"], "id": entry["id"]}}


def register_json(args, name, base, host, path):
    previous = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
    entry = dict(base)
    if host == "claude":
        entry = {"type": "http", **entry}
    text, action = json_upsert(previous, name, entry)
    if action != "reused":
        backup = write_checked(path, text, previous if path.is_file() else None)
    else:
        backup = None
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    stored = (data.get("mcpServers") or {}).get(name) or {}
    return {"host": host, "path": str(path), "action": action,
            "backup": str(backup) if backup else None,
            "verified": stored.get("url") == base["url"],
            "applies": "客户端重启/重载配置后生效",
            "entry": {"name": name, "url": base["url"]}}


def register_codex(args, name, base):
    cli = shutil.which("codex")
    if not cli:
        raise ValueError("Codex CLI not found; refusing to guess config.toml shape")
    listed = subprocess.run([cli, "mcp", "list"], capture_output=True, encoding="utf-8",
                            timeout=120)
    if name in (listed.stdout or ""):
        return {"host": "codex", "action": "reused", "verified": True,
                "applies": "已存在的 Codex MCP 条目", "entry": {"name": name}}
    return {"host": "codex", "action": "unsupported",
            "error": "Codex CLI present but token-bearing registration was not "
                     "automated; run `codex mcp add` manually",
            "verified": False}


HOSTS = {"dsh": register_dsh,
         "antigravity": lambda a, n, b: register_json(a, n, b, "antigravity",
                                                     antigravity_config(a)),
         "claude": lambda a, n, b: register_json(a, n, b, "claude", claude_config(a)),
         "json": lambda a, n, b: register_json(a, n, b, "json", Path(a.config)),
         "codex": register_codex}


def run(args):
    base = endpoint(args)
    name = args.name or entry_name(args.provider, args.project, args.engine_minor)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name):
        raise ValueError(f"Entry name {name!r} violates [A-Za-z0-9_-]{{1,32}}")
    hosts = [args.client] if args.client != "auto" else detect(args)
    if not hosts:
        return {"ok": False, "stage": "detect",
                "error": "No supported Agent host detected",
                "detected": [], "name": name,
                "next": "pass --client <dsh|claude|antigravity|json|codex> with --config"}
    if args.dry_run:
        return {"ok": True, "name": name, "client": args.client, "url": args.url,
                "dry_run": True,
                "would_write": [{"host": host, "path": str(
                    {"dsh": dsh_config, "antigravity": antigravity_config,
                     "claude": claude_config, "json": lambda a: Path(a.config),
                     "codex": codex_config}[host](args)),
                    "entry": {"name": name, "url": base["url"]}} for host in hosts],
                "agent_direct_call": "dry-run only; nothing written"}
    reports = []
    for host in hosts:
        try:
            report = HOSTS[host](args, name, base)
            report["ok"] = report.get("verified", False) or report.get("action") == "reused"
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            report = {"host": host, "ok": False, "action": "failed",
                      "error": f"{type(exc).__name__}: {redact(exc)}"}
        reports.append(report)
    payload = {"ok": all(r.get("ok") for r in reports), "name": name,
               "client": args.client, "url": args.url,
               "agent_direct_call": "registration only; current Agent still needs a "
                                    "reload before mcp__<serverName>__* tools exist",
               "hosts": reports}
    if args.dry_run:
        payload["dry_run"] = True
        payload["would_write"] = [{"host": r["host"], "entry": r.get("entry")}
                                  for r in reports]
    return payload


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", default="auto",
                        choices=["auto", "dsh", "claude", "antigravity", "json", "codex"])
    parser.add_argument("--config", help="Explicit host config path")
    parser.add_argument("--profile", help="DSH profile name (default: desktop)")
    parser.add_argument("--project", help="Target .uproject (used for naming/scope)")
    parser.add_argument("--provider", default="pinwright")
    parser.add_argument("--engine-minor", help="e.g. 5.4, used in the entry name")
    parser.add_argument("--name", help="Explicit entry/server name")
    parser.add_argument("--url", required=True)
    parser.add_argument("--token-file")
    parser.add_argument("--token-env")
    parser.add_argument("--bearer-raw", action="store_true",
                        help="Token already contains the auth scheme")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        payload = run(args)
    except (OSError, ValueError, KeyError) as exc:
        payload = {"ok": False, "stage": "internal",
                   "error": f"{type(exc).__name__}: {redact(exc)}"}
    payload["url"] = redact(payload.get("url", ""))
    for host in payload.get("hosts") or []:
        if host.get("entry", {}).get("url"):
            host["entry"]["url"] = redact(host["entry"]["url"])
    sys.stdout.write(json.dumps(payload, ensure_ascii=False,
                                indent=None if args.json else 2) + "\n")
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
