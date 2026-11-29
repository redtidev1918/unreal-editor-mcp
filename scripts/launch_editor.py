"""Launch or reuse a target UE editor, then wait for its MCP listener to appear.

Read-only towards other projects: never kills editors and never touches the
project file. The dynamic port/token stay where the provider put them.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover

LAUNCHER_DATA = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / \
    "Epic/UnrealEngineLauncher/LauncherInstalled.dat"
DEFAULT_TIMEOUT = 300
NO_WINDOW = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS


class LaunchError(RuntimeError):
    def __init__(self, stage, message, **details):
        super().__init__(message)
        self.stage = stage
        self.details = details


def engine_version(engine):
    version = discover.read_json(Path(engine) / "Engine/Build/Build.version")
    for field in ("MajorVersion", "MinorVersion", "PatchVersion"):
        if field not in version:
            raise LaunchError("engine", f"Build.version lacks {field}", engine=str(engine))
    return version


def engine_minor(version):
    return f"{int(version['MajorVersion'])}.{int(version['MinorVersion'])}"


def launcher_installations(path=None):
    data = discover.read_json(Path(path or LAUNCHER_DATA))
    return [x for x in data.get("InstallationList") or [] if x.get("InstallLocation")]


def registry_engine(association):
    """Resolve a GUID/registry EngineAssociation to an install directory."""
    if os.name != "nt":
        return None
    reg = str(association).replace("'", "''")
    script = ("$ErrorActionPreference='SilentlyContinue';"
              "foreach($k in @('HKLM:\\SOFTWARE\\EpicGames\\Unreal Engine\\" + reg + "',"
              "'HKCU:\\SOFTWARE\\EpicGames\\Unreal Engine\\" + reg + "')){"
              "$v=(Get-ItemProperty -Path $k).InstalledDirectory;"
              "if($v){$v;break}}")
    try:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                              "-Command", script], capture_output=True, encoding="utf-8",
                             timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(out) if out else None


def candidate_engines(version=None, association=None, installs=None):
    """Ordered candidate install roots, cheapest unambiguous sources first."""
    found = []
    for entry in installs if installs is not None else launcher_installations():
        found.append(Path(entry["InstallLocation"]))
    if association:
        resolved = registry_engine(association)
        if resolved:
            found.append(resolved)
    seen, ordered = set(), []
    for path in found:
        marker = discover.key(path)
        if marker not in seen:
            seen.add(marker)
            ordered.append(path)
    if version is None:
        return ordered
    return [p for p in ordered if (p / "Engine/Build/Build.version").is_file() and
            engine_minor(engine_version(p)) == version]


def resolve_engine(project, explicit=None, installs=None):
    """Actual engine root for a project: explicit > launcher > registry association."""
    if explicit:
        try:
            engine = Path(explicit).resolve(strict=True)
        except OSError as exc:
            raise LaunchError("engine", f"Explicit engine path is unavailable: {exc}",
                              engine=str(explicit)) from exc
        if not (engine / "Engine/Binaries/Win64/UnrealEditor.exe").is_file():
            raise LaunchError("engine", "Explicit engine lacks UnrealEditor.exe", engine=str(engine))
        return engine
    config = discover.read_json(project)
    association = str(config.get("EngineAssociation") or "").strip()
    version = None
    if association and association[0].isdigit():
        version = ".".join(association.split(".")[:2])
    matches = [p for p in candidate_engines(version, association, installs)
               if (p / "Engine/Binaries/Win64/UnrealEditor.exe").is_file()]
    if not matches:
        raise LaunchError("engine", "No installed engine matches EngineAssociation "
                          f"{association!r}", association=association)
    if len(matches) > 1:
        raise LaunchError("engine", f"EngineAssociation {association!r} is ambiguous",
                          candidates=[str(p) for p in matches])
    engine = matches[0].resolve()
    actual = engine_minor(engine_version(engine))
    if version and actual != version:
        raise LaunchError("engine", f"Engine {actual} does not match association {version}")
    return engine


def running_editors(project, snap=None):
    snap = snap or discover.snapshot()
    return [{"pid": int(p["ProcessId"]), "exe": p.get("ExecutablePath"),
             "command_line": p.get("CommandLine")}
            for p in snap["processes"] if discover.project_matches(p.get("CommandLine"), project)]


def ambiguous_listeners(project, snap, candidates, provider_hints=()):
    other_editors = set()
    for process in snap["processes"]:
        command = process.get("CommandLine")
        paths = discover.project_paths(command)
        if (len(paths) == 1 and paths[0].is_absolute() and paths[0].is_file()
                and not discover.project_matches(command, project)):
            other_editors.add(int(process["ProcessId"]))
    # The target's old log can mention a local port now owned by another project.
    return [row["url"] for row in candidates
            if set(row.get("listener_pids", [])) - other_editors
            and (not provider_hints or not row.get("provider_hint")
                 or any(hint in row["provider_hint"].casefold() for hint in provider_hints))]


def launch_command(engine, project, extra=()):
    exe = Path(engine) / "Engine/Binaries/Win64/UnrealEditor.exe"
    return [str(exe), str(project), "-log", *extra]


def wait_ready(project, engine, pid, timeout=DEFAULT_TIMEOUT, interval=5,
               discover_fn=None, sleeper=time.sleep, clock=time.monotonic,
               alive=None):
    """Poll until a listener owned by `pid` is published for this very project."""
    discover_fn = discover_fn or discover.discover
    alive = alive or (lambda _pid: True)
    deadline = clock() + timeout
    last = None
    while True:
        try:
            report = discover_fn(project, engine)
        except Exception as exc:  # discovery is shell-backed; retry rather than abort
            report = {"errors": [f"{type(exc).__name__}: {exc}"], "http_candidates": []}
        last = report
        candidates = [c for c in report.get("http_candidates") or []
                      if c.get("listener_pids") == [pid]]
        if candidates and not report.get("errors"):
            return {"ready": True, "pid": pid, "candidates": candidates,
                    "editor_pids": report.get("editor_pids"), "discover": report}
        if not alive(pid):
            raise LaunchError("wait", "Editor exited before publishing an MCP listener",
                              pid=pid, discover=last)
        if clock() >= deadline:
            raise LaunchError("wait", f"Timed out after {timeout}s waiting for MCP listener",
                              pid=pid, discover=last)
        sleeper(interval)


def log_tail(log_path, lines=12):
    try:
        with Path(log_path).open("rb") as stream:
            size = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, size - 128 * 1024))
            text = stream.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    return text.splitlines()[-lines:]


def startup_diagnostics(editor_log, started_at, engine):
    startup = {"editor_log": str(editor_log)}
    try:
        if editor_log.stat().st_mtime < started_at:
            return startup
    except OSError:
        return startup
    tail = log_tail(editor_log, 120)
    for line in reversed(tail):
        match = re.search(r"LogTurnkeySupport: Completed SDK detection: ExitCode = (-?\d+)", line)
        if match:
            code = int(match[1])
            startup["turnkey_sdk_exit_code"] = code
            if code:
                startup["hint"] = "Inspect the Unreal AutomationTool log and shared Build.bat lock access before retrying."
            break
    if engine == "5.4" and any("no writable nodes available" in line for line in tail):
        startup["cache_hint"] = (
            "Check that a local data cache is writable, then retry with "
            "--extra-arg=-ddc=InstalledNoZenLocalFallback.")
    return startup


def prepare(project, engine=None, extra=(), dry_run=False, timeout=DEFAULT_TIMEOUT,
            discover_fn=None, popen=None, sleeper=time.sleep, require_http=True, provider_hints=()):
    """Return {action: reused|launched|planned, ...} for the target project."""
    project = Path(project).resolve(strict=True)
    if project.suffix.lower() != ".uproject":
        raise LaunchError("project", "Target is not a .uproject", project=str(project))
    engine = resolve_engine(project, engine)
    version = engine_version(engine)
    snap = discover.snapshot()
    editors = running_editors(project, snap)
    report = {"project": str(project), "engine": str(engine),
              "engine_version": f"{engine_minor(version)}.{int(version['PatchVersion'])}",
              "changelist": version.get("Changelist"),
              "command": launch_command(engine, project, extra)}
    if len(editors) > 1:
        raise LaunchError("reuse", "Multiple editors have this project open", editors=editors)
    if editors:
        report.update(action="reused", pid=editors[0]["pid"])
        if dry_run or not require_http:
            return report
        return {**report, **wait_ready(project, engine, editors[0]["pid"], timeout,
                                       discover_fn=discover_fn, sleeper=sleeper)}
    if dry_run:
        return {**report, "action": "planned"}
    inventory = discover.discover(project, engine)
    occupied = ambiguous_listeners(project, snap, inventory["http_candidates"], provider_hints)
    if occupied or inventory["editor_pids"]:
        raise LaunchError("reuse", "Project discovery sees an active listener or editor but its process identity is ambiguous. Retry from the desktop session.", candidates=occupied)
    log_dir = project.parent / "Saved/MCPLaunch"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    launch_log = log_dir / f"{project.stem}-{stamp}.log"
    started_at = time.time()
    stream = launch_log.open("wb")
    try:
        proc = (popen or (lambda cmd, **kw: subprocess.Popen(cmd, **kw)))(
            report["command"], stdin=subprocess.DEVNULL, stdout=stream,
            stderr=subprocess.STDOUT, close_fds=True,
            creationflags=NO_WINDOW if os.name == "nt" else 0)
    finally:
        stream.close()
    report.update(action="launched", pid=proc.pid, launch_log=str(launch_log))
    if not require_http:
        return report
    try:
        ready = wait_ready(project, engine, proc.pid, timeout, discover_fn=discover_fn,
                           sleeper=sleeper, alive=lambda pid: proc.poll() is None)
    except LaunchError as exc:
        exc.details["launch_log"] = str(launch_log)
        exc.details["log_tail"] = log_tail(launch_log)
        editor_log = project.parent / "Saved/Logs" / (project.stem + ".log")
        exc.details.update(startup_diagnostics(editor_log, started_at, engine_minor(version)))
        raise
    return {**report, **ready}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--engine", type=Path)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--extra-arg", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    report = {"ok": False}
    try:
        result = prepare(args.project, args.engine, args.extra_arg, args.dry_run, args.timeout)
        report.update(ok=True, **{k: v for k, v in result.items() if k != "discover"})
        report["endpoint"] = [{"url": c["url"], "provider_hint": c.get("provider_hint"),
                               "auth": c.get("auth")} for c in result.get("candidates") or []]
    except LaunchError as exc:
        report.update(stage=exc.stage, error=str(exc), details=exc.details)
    except (OSError, ValueError, KeyError) as exc:
        report.update(stage="internal", error=f"{type(exc).__name__}: {exc}")
    sys.stdout.write(json.dumps(report, ensure_ascii=True, indent=None if args.json else 2) + "\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
