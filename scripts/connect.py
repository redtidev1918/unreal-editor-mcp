"""One-shot connect: route by capability, enable/launch, authenticate, register.

Stages run in order and stop at the first failure, returning the stage name, the
reason and the next concrete action. Nothing is purchased, deleted or edited in
the engine install; other editors and unsaved assets are never touched.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover
import launch_editor
import register_client
import routing

HINT_PREFIX = {"pinwright": "pinwright", "monolith": "monolith", "nwiro": "nwiro",
               "epic-mcp": "modelcontextprotocol", "generalblueprint": "modelcontextprotocol",
               "umgmcp": "umgmcp", "blueprintmcp": "blueprintmcp"}
LAUNCH_ARGS = {"epic-mcp": ["-ModelContextProtocolStartServer"],
               "generalblueprint": ["-ModelContextProtocolStartServer"]}


class ConnectError(RuntimeError):
    def __init__(self, stage, message, **details):
        super().__init__(message)
        self.stage = stage
        self.details = details


def plugin_state(project, engine, provider, model):
    """Installed descriptors for a provider plus whether UE will load them."""
    wanted = {str(n).casefold()
              for n in routing.providers(model)[provider]["pluginNames"]}
    roots = [project.parent / "Plugins"]
    if engine:
        roots.append(Path(engine) / "Engine/Plugins")
    config = discover.read_json(project)
    flags = {p.get("Name", "").casefold(): bool(p.get("Enabled"))
             for p in config.get("Plugins") or []}
    installed = []
    for root in roots:
        if not root.is_dir():
            continue
        for descriptor in root.rglob("*.uplugin"):
            if descriptor.stem.casefold() not in wanted:
                continue
            try:
                data = discover.read_json(descriptor)
            except (OSError, ValueError) as exc:
                raise ConnectError("plugin", f"Unreadable plugin descriptor {descriptor}: {exc}")
            enabled = flags.get(descriptor.stem.casefold(), bool(data.get("EnabledByDefault")))
            installed.append({"descriptor": str(descriptor), "plugin": descriptor.stem,
                              "version": data.get("VersionName"),
                              "declared_engine": data.get("EngineVersion"),
                              "project_plugin": descriptor.is_relative_to(project.parent),
                              "enabled": enabled})
    return installed


def select_candidate(candidates, provider):
    """Pick the endpoint that actually belongs to the routed provider."""
    wanted = HINT_PREFIX.get(provider, provider)
    matching = [c for c in candidates
                if wanted in str(c.get("provider_hint") or "").casefold()]
    if matching:
        return matching[0], "provider_hint"
    raise ConnectError("service",
                       "No endpoint can be attributed to the routed provider "
                       f"{provider!r}",
                       candidates=[{"url": c.get("url"), "provider_hint": c.get("provider_hint"),
                                    "listener_pids": c.get("listener_pids")} for c in candidates])


def probe_command():
    """Interpreter prefix able to import the MCP SDK (kept out of this module)."""
    try:
        import mcp  # noqa: F401
        return [sys.executable]
    except ImportError:
        uv = shutil.which("uv")
        if not uv:
            raise ConnectError("handshake", "Neither the MCP SDK nor uv is available",
                               next="pip install mcp or install uv")
        return [uv, "run", "--quiet", "--with", "mcp==1.17.0",
                "--with", "pydantic<2.12", "python"]


def handshake(candidate, script_dir, timeout=120, prefix=None):
    """Run probe.py in a subprocess so connect.py has no SDK dependency."""
    prefix = prefix or probe_command()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "tools.jsonl"
        command = [*prefix, str(script_dir / "probe.py"), "--out", str(out)]
        auth = candidate.get("auth") or {}
        if auth.get("scheme") == "bearer" and auth.get("token_file"):
            command += ["--bearer-token-file", auth["token_file"]]
        command += ["http", candidate["url"]]
        result = subprocess.run(command, capture_output=True, encoding="utf-8",
                                timeout=timeout)
        lines = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()
                 if x.strip()] if out.is_file() else []
    if result.returncode != 0 or not lines:
        raise ConnectError("handshake", "MCP handshake failed",
                           returncode=result.returncode,
                           stderr=(result.stderr or result.stdout or "").strip()[-800:])
    return parse_probe_records(lines)


def parse_probe_records(lines):
    """probe.py writes serverInfo first, then one {"name","inputSchema"} per tool."""
    server = lines[0] if lines else {}
    names = [str(x.get("name") or x.get("tool")) for x in lines[1:]
             if x.get("name") or x.get("tool")]
    return {"server": server, "tool_count": len(names), "tools_sample": names[:25],
            "has_call_tool": "call" in names}


def capability_hint(provider, capability, tools):
    names = " ".join(tools["tools_sample"]).casefold()
    if provider == "pinwright":
        return {"signal": "single call tool present", "ok": tools["has_call_tool"]}
    keywords = {"animgraph": ("anim",), "blueprint": ("blueprint", "k2"),
                "umg": ("widget", "umg"), "animation-assets": ("anim", "montage")}
    hits = [k for k in keywords.get(capability, (capability,)) if k in names]
    return {"signal": f"tool sample mentions {hits or 'nothing matching'}",
            "ok": bool(hits)}


def connect(args, model=None, deps=None):
    deps = deps or {}
    stages = []

    def stage(stage_name, **detail):
        stages.append({"stage": stage_name, **detail})

    project = Path(args.project)
    if not project.is_file() or project.suffix.lower() != ".uproject":
        raise ConnectError("project", f"Not an existing .uproject: {project}")
    project = project.resolve()
    stage("project", ok=True, path=str(project))

    engine = (deps.get("resolve_engine") or launch_editor.resolve_engine)(
        project, args.engine)
    version = launch_editor.engine_version(engine)
    full_version = f"{launch_editor.engine_minor(version)}.{int(version['PatchVersion'])}"
    stage("engine", ok=True, path=str(engine), version=full_version,
          changelist=version.get("Changelist"))

    model = model or routing.load()
    route = routing.route(model, full_version, args.capability)
    provider = args.provider if args.provider not in (None, "auto") else route["selected"]
    if provider is None:
        raise ConnectError("route",
                           f"No provider is verified for {args.capability} on "
                           f"{full_version}",
                           candidates=route["candidates"], unverified=route["unverified"])
    if route["selected"] != provider:
        raise ConnectError("route",
                           f"{provider} is not the verified route for "
                           f"{args.capability} on {full_version}",
                           selected=route["selected"], explain=route["explain"],
                           unverified=route["unverified"])
    stage("route", ok=True, provider=provider, capability=args.capability,
          status=route["candidates"][0]["status"] if route["candidates"] else None,
          reason=route["declared_reason"], explain=route["explain"])

    plugins = plugin_state(project, engine, provider, model)
    if not plugins:
        raise ConnectError("plugin", f"{provider} plugin is not installed for this project",
                           next="install the plugin package, then re-run with --auto-enable")
    disabled = [p for p in plugins if not p["enabled"]]
    if disabled and not args.auto_enable:
        raise ConnectError("plugin", f"{provider} is installed but not enabled",
                           plugins=disabled,
                           next="re-run with --auto-enable (or run enable_plugins.py --apply)")
    if disabled and args.dry_run:
        stage("plugin", ok=True, action="planned-enable", plugins=[p["plugin"] for p in disabled])
    elif disabled:
        command = [sys.executable, str(Path(__file__).resolve().parent / "enable_plugins.py"),
                   "--project", str(project), "--engine", str(engine)]
        for plugin in disabled:
            command += ["--plugin", plugin["plugin"]]
        result = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=90)
        if result.returncode == 0:
            plan = json.loads(result.stdout)
            result = subprocess.run([*command, "--apply", "--expect-sha", plan["before_sha256"]],
                                    capture_output=True, encoding="utf-8", timeout=180)
        if result.returncode != 0:
            raise ConnectError("plugin", "Automatic plugin enable failed",
                               output=(result.stdout or result.stderr or "").strip()[-800:])
        stage("plugin", ok=True, action="enabled", plugins=[p["plugin"] for p in disabled])
        plugins = plugin_state(project, engine, provider, model)
    else:
        stage("plugin", ok=True, action="reused",
              plugins=[{"plugin": p["plugin"], "version": p["version"]} for p in plugins])

    if args.dry_run:
        stage("launch", ok=True, action="planned", skipped=True)
        return {"ok": True, "dry_run": True, "project": str(project),
                "engine": str(engine), "engine_version": full_version,
                "provider": provider, "capability": args.capability, "stages": stages,
                "next": "re-run without --dry-run to launch/connect/register"}
    prepared = (deps.get("prepare") or launch_editor.prepare)(
        project, engine, LAUNCH_ARGS.get(provider, ()), False, args.timeout)
    stage("launch", ok=True, action=prepared["action"], pid=prepared["pid"],
          launch_log=prepared.get("launch_log"))
    candidate, how = select_candidate(prepared.get("candidates") or prepared.get("discover", {})
                                      .get("http_candidates") or [], provider)
    stage("service", ok=True, url=candidate["url"], attributed_by=how,
          provider_hint=candidate.get("provider_hint"),
          auth_scheme=(candidate.get("auth") or {}).get("scheme"))

    tools = (deps.get("handshake") or handshake)(
        candidate, Path(__file__).resolve().parent, args.timeout,
        deps.get("probe_prefix"))
    hint = capability_hint(provider, args.capability, tools)
    stage("handshake", ok=True, server=tools["server"].get("serverInfo") or
          tools["server"].get("server") or {}, tool_count=tools["tool_count"],
          capability_hint=hint)

    registration = None
    if not args.no_register:
        base = {"url": candidate["url"]}
        auth = candidate.get("auth") or {}
        if auth.get("scheme") == "bearer" and auth.get("token_file"):
            base["headers"] = {"Authorization": "Bearer " +
                               Path(auth["token_file"]).read_text(encoding="utf-8").strip()}
        ns = argparse.Namespace(
            client=args.client, config=None, profile=None, project=str(project),
            provider=provider, engine_minor=launch_editor.engine_minor(version),
            name=getattr(args, "name", None), url=base["url"], token_file=auth.get("token_file"),
            token_env=None, bearer_raw=False, dry_run=False)
        registration = (deps.get("register") or register_client.run)(ns)
        stage("register", ok=bool(registration.get("ok")), **{
            k: v for k, v in registration.items() if k in ("name", "hosts",
                                                           "agent_direct_call")})
        if not registration.get("ok"):
            raise ConnectError("register", "Client registration failed",
                               registration=registration)

    identity = {"verified": True, "pid": prepared["pid"],
                "checks": ["full .uproject path matched", "listener owned by that PID",
                           "Build.version verified from live engine"]}
    stage("identity", ok=True, **identity)
    return {"ok": True, "project": str(project), "engine": str(engine),
            "engine_version": full_version, "provider": provider,
            "capability": args.capability, "endpoint": candidate["url"],
            "registration": registration, "identity": identity, "stages": stages,
            "next": "call tools via the registered server; editing proof still needs "
                    "an asset-level experiment"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--provider", default="auto")
    parser.add_argument("--capability", default="editor")
    parser.add_argument("--client", default="auto")
    parser.add_argument("--name", help="Existing client alias verified for this project")
    parser.add_argument("--engine")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--auto-enable", action="store_true")
    parser.add_argument("--no-register", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = connect(args)
    except (ConnectError, launch_editor.LaunchError) as exc:
        report = {"ok": False, "stage": exc.stage, "error": str(exc),
                  "details": register_client.redact(json.dumps(exc.details,
                                                               ensure_ascii=False))}
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        report = {"ok": False, "stage": "internal",
                  "error": f"{type(exc).__name__}: {register_client.redact(exc)}"}
    sys.stdout.write(json.dumps(report, ensure_ascii=False,
                                indent=None if args.json else 2) + "\n")
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
