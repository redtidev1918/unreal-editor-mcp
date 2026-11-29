"""Read-only Windows UE MCP inventory; does not install, register or call MCP."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

PROVIDERS = ("ModelContextProtocol", "ToolsetRegistry", "AllToolsets", "EditorToolset",
             "BlueprintMCP", "UmgMcp", "UnrealMotionGraphicsMCP", "GeneralBlueprint",
             "AnimBP2FP", "Monolith", "PinWright", "Nwiro")
URL = re.compile(r'https?://(?:127\.0\.0\.1|localhost|\[::1\]):\d+/mcp/?(?=[\s"\'<>\],;)]|$)', re.I)
PORT_LOG_PATTERNS = (
    ("ModelContextProtocol", re.compile(r'LogModelContextProtocol:[^\r\n]*\bStarting MCP server on port (\d+)\b', re.I)),
    ("NwiroIntegrationKit", re.compile(r'Nwiro Integration Kit:[^\r\n]*\bMCP server started on port (\d+)\b', re.I)),
    ("Monolith", re.compile(r'LogMonolith:[^\r\n]*\bMonolith MCP server listening on port (\d+)\b', re.I)),
)
# Providers that publish their port/token to files under the project's Saved
# directory instead of writing the endpoint to the editor log. The port is
# dynamic, so it must be re-read on every launch; the token stays in place and
# is never echoed back by this script.
GATEWAY_FILES = (
    ("PinWright", Path("Saved/PinWright/gateway-port"), Path("Saved/PinWright/gateway-token")),
)
# Match strings as complete tokens before matching a trailing comma.
# This preserves commas/brackets and escaped quotes inside JSON strings.
TRAILING_COMMA = re.compile(r'"(?:\\.|[^"\\])*"|,(?=\s*[}\]])')


def loads_ue_json(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        def remove_trailing(match):
            if match.group() != ",":
                return match.group()
            previous = text[:match.start()].rstrip()[-1:]
            # A comma without a preceding value is not a trailing comma.
            return "" if previous and previous not in "[{,:" else match.group()

        return json.loads(TRAILING_COMMA.sub(remove_trailing, text))


def read_json(path):
    return loads_ue_json(path.read_text(encoding="utf-8-sig"))


def key(value):
    return str(value).replace("\\", "/").casefold()


def is_provider_name(value):
    name = re.sub(r"[^a-z0-9]", "", str(value).lower())
    return any(p.lower() in name for p in PROVIDERS)


def project_paths(command):
    return [Path(quoted or bare) for quoted, bare in re.findall(
        r'(?:^|[\s=])(?:"([^"]+\.uproject)"|([^\s"]+\.uproject))(?=$|\s)',
        command or "", re.I)]


def project_matches(command, project):
    command = command or ""
    if re.search(r'(?:^|[\s"=])' + re.escape(key(project)) + r'(?:$|[\s"])', key(command)):
        return True
    # Windows may report an existing project under its DOS 8.3 alias.
    for candidate in project_paths(command):
        if candidate.is_absolute():
            try:
                if candidate.samefile(project):
                    return True
            except OSError:
                continue
    return False


def snapshot():
    if os.name != "nt":
        raise RuntimeError("Windows process discovery unavailable")
    ps = r"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
$p = @(Get-CimInstance Win32_Process -Filter "Name LIKE 'UnrealEditor%.exe' OR Name LIKE 'UE4Editor%.exe'" | Where-Object {
    $_.Name -match '^(UnrealEditor|UE4Editor)(-[A-Za-z0-9_-]+)?\.exe$'
} | Select-Object ProcessId,ExecutablePath,CommandLine)
$l = @(Get-NetTCPConnection -State Listen | Select-Object LocalAddress,LocalPort,OwningProcess)
@{processes=$p;listeners=$l} | ConvertTo-Json -Depth 4 -Compress
"""
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                            capture_output=True, encoding="utf-8", timeout=30, check=True)
    return json.loads(result.stdout)


def listener_owners(listeners, port):
    return sorted({int(x["OwningProcess"]) for x in listeners
                   if int(x["LocalPort"]) == port and
                   x.get("LocalAddress") in ("127.0.0.1", "::1", "0.0.0.0", "::")})


def gateway_candidates(project, listeners):
    """Read provider gateway port files (loopback services that never log a URL)."""
    found = []
    for provider, rel_port, rel_token in GATEWAY_FILES:
        port_file = project.parent / rel_port
        if not port_file.is_file():
            continue
        try:
            port = int(port_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            continue
        if not 1 <= port <= 65535:
            continue
        url = f"http://127.0.0.1:{port}/mcp"
        entry = {"url": url, "listener_pids": listener_owners(listeners, port),
                 "provider_hint": provider, "derived_from_gateway_file": True,
                 "gateway_file": str(port_file)}
        token_file = project.parent / rel_token
        if token_file.is_file() and token_file.stat().st_size:
            # Path only: the token itself is read by the client, never by this report.
            entry["auth"] = {"scheme": "bearer", "token_file": str(token_file)}
        found.append(entry)
    return found


def discover(project, explicit_engine=None):
    config = read_json(project)
    errors = []
    inventory_warnings = []
    try:
        snap = snapshot()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        errors.append(f"Process/listener discovery failed: {exc}")
        snap = {"processes": [], "listeners": []}
    matches = [p for p in snap["processes"] if project_matches(p.get("CommandLine"), project)]
    pids = [int(p["ProcessId"]) for p in matches]
    live_engine = None
    if len(matches) == 1 and matches[0].get("ExecutablePath"):
        live_engine = next((p for p in Path(matches[0]["ExecutablePath"]).parents
                            if (p / "Engine/Build/Build.version").is_file()), None)
    engine = explicit_engine or live_engine
    version = None
    if engine:
        try:
            version = read_json(engine / "Engine/Build/Build.version")
            actual = (int(version["MajorVersion"]), int(version["MinorVersion"]),
                      int(version["PatchVersion"]))
            association = re.fullmatch(r"(\d+)\.(\d+)(?:\.\d+)?",
                                       str(config.get("EngineAssociation", "")))
            if association and tuple(map(int, association.groups())) != actual[:2]:
                errors.append("Project EngineAssociation differs from engine Build.version")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"Invalid Build.version: {exc}")
            version = None
    if len(matches) != 1:
        errors.append("Require one editor with full target .uproject path")
    elif not live_engine:
        errors.append("Cannot verify engine from target editor executable")
    if live_engine and engine and key(engine.resolve()) != key(live_engine.resolve()):
        errors.append("Explicit engine differs from live editor")
    if not version:
        errors.append("Actual Build.version not verified")
    roots = [project.parent / "Plugins"]
    if engine:
        roots.append(engine / "Engine/Plugins")
    roots += [project.parent / x for x in config.get("AdditionalPluginDirectories", [])]
    flags = {p.get("Name", "").casefold(): p.get("Enabled") for p in config.get("Plugins", [])}
    plugins = []
    seen = set()
    for root in roots:
        if not root.is_dir():
            continue
        for file in sorted(root.rglob("*.uplugin")):
            file = file.resolve()
            if file in seen:
                continue
            seen.add(file)
            try:
                data = read_json(file)
                if not isinstance(data, dict):
                    raise ValueError("Plugin descriptor is not an object")
                if not is_provider_name(file.stem + str(data.get("FriendlyName", ""))):
                    continue
                plugins.append({"descriptor": str(file), "version": data.get("VersionName"),
                                "declared_engine": data.get("EngineVersion"),
                                "project_explicit_enabled": flags.get(file.stem.casefold())})
            except (OSError, ValueError) as exc:
                # Inventory is separate from the process/endpoint identity proof.
                # A broken candidate is not selectable until its descriptor is resolved.
                inventory_warnings.append({"descriptor": str(file), "error": str(exc),
                                           "provider_name_candidate": is_provider_name(file.stem)})
    log = project.parent / "Saved/Logs" / (project.stem + ".log")
    listeners = snap["listeners"]
    urls = {}
    if log.is_file():
        try:
            with log.open(encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    for match in URL.finditer(line):
                        url = match.group()
                        try:
                            port = urlsplit(url).port
                            if not port:
                                continue
                        except ValueError:
                            continue
                        owners = sorted({int(x["OwningProcess"]) for x in listeners
                                         if int(x["LocalPort"]) == port and
                                         x.get("LocalAddress") in ("127.0.0.1", "::1", "0.0.0.0", "::")})
                        urls[url] = {"url": url, "listener_pids": owners}
                    for provider_hint, pattern in PORT_LOG_PATTERNS:
                        match = pattern.search(line)
                        if not match:
                            continue
                        port = int(match.group(1))
                        if not (1 <= port <= 65535):
                            continue
                        url = f"http://127.0.0.1:{port}/mcp"
                        owners = sorted({int(x["OwningProcess"]) for x in listeners
                                         if int(x["LocalPort"]) == port and
                                         x.get("LocalAddress") in ("127.0.0.1", "::1", "0.0.0.0", "::")})
                        entry = urls.setdefault(url, {"url": url, "listener_pids": owners})
                        entry["listener_pids"] = owners
                        entry["provider_hint"] = provider_hint
                        entry["derived_from_port_log"] = True
        except OSError as exc:
            errors.append(f"Cannot read target editor log: {exc}")
    for entry in gateway_candidates(project, listeners):
        same = urls.get(entry["url"])
        if not entry["listener_pids"]:
            # A stale port file would otherwise look like a live endpoint.
            entry["stale_gateway_file"] = True
        if same is None:
            urls[entry["url"]] = entry
            continue
        same["listener_pids"] = sorted({*same["listener_pids"], *entry["listener_pids"]})
        same.update({k: v for k, v in entry.items() if k != "listener_pids"})
    for candidate in urls.values():
        candidate["state"] = ("pid_match_identity_probe_required"
                              if not errors and candidate["listener_pids"] == pids and len(pids) == 1
                              else "unverified")
    return {"project": str(project), "engine_association": config.get("EngineAssociation"),
            "engine_root": str(engine) if engine else None, "build_version": version,
            "editor_pids": pids, "plugins_not_load_verified": plugins,
            "target_listeners": [x for x in listeners if int(x["OwningProcess"]) in pids],
            "log": str(log), "http_candidates": list(urls.values()), "errors": errors,
            "inventory_warnings": inventory_warnings,
            "next": "Confirm loaded provider and live project identity, inspect schema, "
                    "register current Agent, read known asset. Do not assume a port is an MCP."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--engine", type=Path)
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    if project.suffix.lower() != ".uproject" or not project.is_file():
        parser.error("--project requires an existing .uproject file")
    print(json.dumps(discover(project, args.engine.resolve(strict=True) if args.engine else None),
                     ensure_ascii=True, indent=2))
