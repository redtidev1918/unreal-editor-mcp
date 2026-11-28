"""Plan/apply installed UE MCP plugin activation in a closed Windows project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import uuid

from discover import loads_ue_json, read_json, project_matches, snapshot

PLATFORM = "Win64"
TARGET = "Editor"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def version_tuple(value):
    match = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?", str(value))
    return tuple(int(x or 0) for x in match.groups()) if match else None


def applicable(ref):
    for key, value in (("Platform", PLATFORM), ("Target", TARGET)):
        allow = ref.get(key + "AllowList", ref.get("Whitelist" + key + "s", []))
        deny = ref.get(key + "DenyList", ref.get("Blacklist" + key + "s", []))
        if (allow and value not in allow) or value in deny:
            return False
        if key == "Platform" and ref.get("HasExplicitPlatforms") and not allow:
            return False
    if ref.get("TargetConfigurationAllowList") or ref.get("TargetConfigurationDenyList"):
        raise ValueError("Configuration-specific plugin reference requires manual review")
    return True


def index_plugins(project, engine, data):
    roots = [project.parent / "Plugins", engine / "Engine/Plugins"]
    roots += [project.parent / x for x in data.get("AdditionalPluginDirectories", [])]
    index = {}
    seen = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("*.uplugin"):
            path = path.resolve()
            if path in seen:
                continue
            seen.add(path)
            index.setdefault(path.stem.casefold(), []).append(path)
    return index


def make_plan(project, engine, names, raw):
    data = loads_ue_json(raw.decode("utf-8-sig"))
    build = read_json(engine / "Engine/Build/Build.version")
    actual = tuple(int(build[k]) for k in ("MajorVersion", "MinorVersion", "PatchVersion"))
    assoc = version_tuple(data.get("EngineAssociation", ""))
    if assoc and assoc[:2] != actual[:2]:
        raise ValueError("Project EngineAssociation does not match selected engine")
    index = index_plugins(project, engine, data)
    refs = data.setdefault("Plugins", [])
    if not isinstance(refs, list):
        raise ValueError("Invalid project Plugins list")
    existing = {}
    for ref in refs:
        key = ref["Name"].casefold()
        if key in existing:
            raise ValueError("Duplicate plugin reference: " + ref["Name"])
        existing[key] = ref

    selected = {}
    visiting = set()
    changes = []
    warnings = []
    if not assoc:
        warnings.append("Non-numeric EngineAssociation: verify registered engine path separately")

    def visit(name, reason, requested_version=None):
        key = name.casefold()
        paths = index.get(key, [])
        if len(paths) != 1:
            raise ValueError(f"{name}: expected one installed descriptor, found {len(paths)}")
        path = paths[0]
        desc = read_json(path)
        if requested_version is not None and desc.get("Version") != requested_version:
            raise ValueError(f"{name}: required descriptor Version {requested_version} not installed")
        if key in visiting:
            raise ValueError(f"Plugin dependency cycle: {name}")
        if key in selected:
            return
        visiting.add(key)
        declared = desc.get("EngineVersion")
        required = version_tuple(declared) if declared else None
        if declared and (required is None or required[:2] != actual[:2] or required > actual):
            raise ValueError(f"{name}: declared EngineVersion {declared} conflicts with {actual}")
        platforms = desc.get("SupportedTargetPlatforms", [])
        if (platforms and PLATFORM not in platforms) or (desc.get("HasExplicitPlatforms") and not platforms):
            raise ValueError(f"{name}: no verified Win64 support")
        old = existing.get(key)
        if old and not applicable(old):
            raise ValueError(f"{name}: project reference excludes this platform/target")
        for dep in desc.get("Plugins", []):
            if dep.get("Enabled", True) and not dep.get("Optional", False) and applicable(dep):
                visit(dep["Name"], "required by " + path.stem, dep.get("RequestedVersion"))
        visiting.remove(key)
        selected[key] = {"name": path.stem, "descriptor": str(path),
                         "version": desc.get("VersionName"), "engine_version": declared,
                         "reason": reason, "has_modules": bool(desc.get("Modules"))}
        if not declared and desc.get("Modules"):
            warnings.append(f"{path.stem}: no EngineVersion; editor build/load still required")
        if old is None:
            new = {"Name": path.stem, "Enabled": True}
            refs.append(new)
            existing[key] = new
            changes.append({"name": path.stem, "old": "absent", "new": True, "reason": reason})
        elif old.get("Enabled") is not True:
            changes.append({"name": path.stem, "old": old.get("Enabled"), "new": True, "reason": reason})
            old["Enabled"] = True

    for name in names:
        visit(name, "selected MCP/tool provider")
    return data, {"project": str(project), "engine": str(engine), "build_version": build,
                  "before_sha256": sha(raw), "plugins": list(selected.values()),
                  "changes": changes, "warnings": warnings,
                  "state": "planned_not_build_or_load_verified"}


def require_closed(project):
    # If process discovery fails or any editor identity is ambiguous, fail closed.
    for proc in snapshot()["processes"]:
        command = proc.get("CommandLine") or ""
        if project_matches(command, project):
            raise RuntimeError("Target editor running; save and close it normally before applying")
        if not re.search(r'(?i)(?:^|[\s"=])[A-Z]:[\\/][^"\r\n]+?\.uproject(?:$|[\s"])', command):
            raise RuntimeError("An editor has ambiguous project identity; cannot safely apply")


def encode_project(data, raw):
    newline = "\r\n" if b"\r\n" in raw else "\n"
    text = (json.dumps(data, ensure_ascii=False, indent="\t") + "\n").replace("\n", newline)
    return text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")


def atomic_replace(path, content):
    fd, temp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp, stat.S_IMODE(path.stat().st_mode))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def apply_plan(project, raw, data, report, expected):
    if expected != sha(raw):
        raise RuntimeError("Project changed since dry run; re-plan")
    if not report["changes"]:
        report["state"] = "already_explicitly_enabled_not_load_verified"
        return
    require_closed(project)
    lock = project.with_name(project.name + ".mcp-enable.lock")
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.close(fd)
        if project.read_bytes() != raw:
            raise RuntimeError("Project changed concurrently; re-plan")
        after = encode_project(data, raw)
        backup = project.parent / "Saved/MCPActivation" / uuid.uuid4().hex
        backup.mkdir(parents=True, exist_ok=False)
        (backup / project.name).write_bytes(raw)
        manifest = {"project": str(project), "before_sha256": sha(raw),
                    "after_sha256": sha(after), "backup": str(backup / project.name)}
        (backup / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if project.read_bytes() != raw:
            raise RuntimeError("Project changed before write; re-plan")
        atomic_replace(project, after)
        if project.read_bytes() != after:
            raise RuntimeError("Project read-back mismatch; backup: " + str(backup))
        report.update({"state": "enabled_in_project_not_load_verified", "rollback": manifest,
                       "manifest": str(backup / "manifest.json")})
    finally:
        lock.unlink(missing_ok=True)


def restore(project, manifest_path):
    project = Path(project).resolve(strict=True)
    manifest = read_json(manifest_path)
    if Path(manifest["project"]).resolve() != project:
        raise RuntimeError("Backup belongs to another project")
    require_closed(project)
    lock = project.with_name(project.name + ".mcp-enable.lock")
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.close(fd)
        before = Path(manifest["backup"]).read_bytes()
        if sha(before) != manifest["before_sha256"]:
            raise RuntimeError("Backup hash mismatch")
        if sha(project.read_bytes()) != manifest["after_sha256"]:
            raise RuntimeError("Project changed after activation; do not overwrite, merge manually")
        atomic_replace(project, before)
        if project.read_bytes() != before:
            raise RuntimeError("Rollback read-back mismatch")
    finally:
        lock.unlink(missing_ok=True)
    return {"project": str(project), "state": "restored_original_project_bytes"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--engine", type=Path, help="Verified actual engine root")
    parser.add_argument("--plugin", action="append", help="Exact installed .uplugin basename; repeat")
    parser.add_argument("--apply", action="store_true", help="Authorized project-only activation")
    parser.add_argument("--expect-sha", help="before_sha256 from dry run")
    parser.add_argument("--restore", type=Path, help="Restore from this activation manifest")
    args = parser.parse_args()
    try:
        project = args.project.resolve(strict=True)
        if project.suffix.lower() != ".uproject" or not project.is_file():
            raise ValueError("Expected existing .uproject")
        if args.restore:
            if args.apply or args.plugin:
                raise ValueError("--restore cannot be combined with activation")
            report = restore(project, args.restore.resolve(strict=True))
        else:
            if not args.engine or not args.plugin:
                raise ValueError("Activation requires --engine and one or more --plugin names")
            raw = project.read_bytes()
            data, report = make_plan(project, args.engine.resolve(strict=True), args.plugin, raw)
            if args.apply:
                apply_plan(project, raw, data, report, args.expect_sha)
        print(json.dumps(report, ensure_ascii=True, indent=2))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"state": "blocked", "error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
