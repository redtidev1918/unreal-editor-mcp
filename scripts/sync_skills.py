"""Synchronise the skill repo and verify every installed copy's real version.

Fast-forward only: dirty trees, diverged branches and local-only commits are
reported and left alone. Junctions are verified, never recreated.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HOME = Path.home()
DEFAULT_COPY = "unreal-editor-mcp"


class SyncError(RuntimeError):
    pass


def git(path, *args, timeout=120):
    result = subprocess.run(["git", "-C", str(path), *args], capture_output=True,
                            encoding="utf-8", timeout=timeout)
    if result.returncode != 0:
        raise SyncError(f"git {' '.join(args)} failed in {path}: "
                        f"{(result.stderr or result.stdout).strip()}")
    return result.stdout.strip()


def git_ok(path, *args):
    try:
        return git(path, *args)
    except (SyncError, OSError, subprocess.SubprocessError):
        return None


def repo_state(path):
    state = {"path": str(path), "exists": Path(path).is_dir()}
    if not state["exists"]:
        state.update(git=False, error="path does not exist")
        return state
    if not (Path(path) / ".git").exists():
        state.update(git=False)
        return state
    state.update(
        git=True,
        head=git_ok(path, "rev-parse", "HEAD"),
        branch=git_ok(path, "rev-parse", "--abbrev-ref", "HEAD"),
        dirty=bool((git_ok(path, "status", "--porcelain") or "").strip()),
        remote=git_ok(path, "remote", "get-url", "origin"),
    )
    return state


def version_fingerprint(path):
    skill = Path(path) / "SKILL.md"
    try:
        digest = hashlib.sha256(skill.read_bytes()).hexdigest()
    except OSError:
        digest = None
    capabilities = Path(path) / "capabilities.json"
    return {"skill_md_sha256": digest,
            "capabilities_sha256": hashlib.sha256(capabilities.read_bytes()).hexdigest()
            if capabilities.is_file() else None}


def is_junction(path, realpath=None):
    realpath = realpath or os.path.realpath
    path = Path(path)
    if not path.exists():
        return False
    return os.path.normcase(realpath(str(path))) != os.path.normcase(os.path.abspath(str(path)))


def classify(path, main_repo, realpath=None):
    realpath = realpath or os.path.realpath
    path = Path(path)
    if not path.exists():
        return {"kind": "missing"}
    if is_junction(path, realpath):
        target = realpath(str(path))
        main = os.path.normcase(os.path.abspath(str(Path(main_repo))))
        return {"kind": "junction", "target": target,
                "points_to_main": os.path.normcase(target) == main}
    if (path / ".git").exists():
        return {"kind": "clone"}
    return {"kind": "copy"}


def remote_state(repo, remote="main", do_fetch=True):
    name = remote.split("/")[0] if "/" in remote else "origin"
    if do_fetch:
        git(repo, "fetch", "--prune", name)
    ref = remote if "/" in remote else f"origin/{remote}"
    head = git(repo, "rev-parse", "HEAD")
    tips = git_ok(repo, "rev-parse", ref)
    if not tips:
        raise SyncError(f"Remote ref {ref} not found")
    counts = git_ok(repo, "rev-list", "--left-right", "--count", f"HEAD...{ref}")
    ahead, behind = (int(x) for x in (counts or "0\t0").split("\t"))
    dirty = bool((git_ok(repo, "status", "--porcelain") or "").strip())
    return {"head": head, "remote_ref": ref, "remote_head": tips, "ahead": ahead,
            "behind": behind, "dirty": dirty,
            "up_to_date": head == tips}


def sync_main(repo, remote="main", do_fetch=True):
    before = repo_state(repo)
    if not before.get("git"):
        raise SyncError(f"{repo} is not a git checkout")
    state = remote_state(repo, remote, do_fetch)
    report = {"path": str(repo), **state, "action": "none"}
    if state["up_to_date"]:
        report["action"] = "up-to-date"
        return report
    if state["dirty"]:
        report.update(action="blocked", reason="工作区有未提交修改，拒绝快进")
        return report
    if state["ahead"]:
        report.update(action="blocked",
                      reason=f"本地有 {state['ahead']} 个独有提交，未推送，拒绝覆盖")
        return report
    git(repo, "merge", "--ff-only", state["remote_ref"])
    report.update(action="fast-forwarded", head=git(repo, "rev-parse", "HEAD"))
    return report


def check_copy(path, main_repo, main_remote, remote="main", do_fetch=False, check_only=False):
    info = classify(path, main_repo)
    report = {"path": str(path), **info, "main_version": version_fingerprint(main_repo)}
    if info["kind"] == "missing":
        report.update(ok=False, in_sync=False, error="未安装此副本")
        return report
    if info["kind"] == "junction":
        report["in_sync"] = bool(info.get("points_to_main"))
        report["ok"] = report["in_sync"]
        if not report["in_sync"]:
            report["error"] = "Junction 指向的不是主仓库，未做任何改动"
        return report
    if info["kind"] == "copy":
        report["version"] = version_fingerprint(path)
        report["in_sync"] = (report["version"]["skill_md_sha256"] ==
                             report["main_version"]["skill_md_sha256"])
        report["ok"] = report["in_sync"]
        report["action"] = "left-alone"
        if not report["in_sync"]:
            report["error"] = "普通目录副本与主仓库不一致；不自动覆盖"
        return report
    report["version"] = version_fingerprint(path)
    state = repo_state(path)
    report.update(head=state.get("head"), branch=state.get("branch"),
                  dirty=state.get("dirty"), remote=state.get("remote"))
    try:
        synced = ({**remote_state(path, remote, False), "action": "checked"}
                  if check_only else sync_main(path, remote, do_fetch))
    except (SyncError, OSError, subprocess.SubprocessError) as exc:
        report.update(ok=False, in_sync=False, error=str(exc))
        return report
    report.update(action=synced["action"], behind=synced.get("behind"),
                  head=synced.get("head"), reason=synced.get("reason"))
    report["version"] = version_fingerprint(path)
    report["in_sync"] = synced.get("head") == main_remote and not synced.get("dirty")
    report["ok"] = bool(report["in_sync"])
    if report["action"] == "blocked":
        report.setdefault("error", report.get("reason"))
    return report


def run(repo, remote="main", do_fetch=True, check_only=False,
        copies=(), codex=True, antigravity=True, home=None):
    repo = Path(repo).resolve()
    home = Path(home) if home else HOME
    main = sync_main(repo, remote, do_fetch) if not check_only else {
        "path": str(repo), **remote_state(repo, remote, False), "action": "checked"}
    main_version = version_fingerprint(repo)
    targets = []
    if codex:
        targets.append(home / ".codex/skills" / DEFAULT_COPY)
    if antigravity:
        targets.append(home / ".gemini/antigravity/skills" / DEFAULT_COPY)
    targets.extend(Path(p) for p in copies)
    checks = [check_copy(path, repo, main.get("head") or main.get("remote_head"),
                         remote, do_fetch=do_fetch, check_only=check_only) for path in targets]
    for check in checks:
        check["main_version"] = main_version
    errors = []
    if main.get("action") == "blocked":
        errors.append(main.get("reason"))
    errors += [c.get("error") or f"Skill differs from main: {c['path']}"
               for c in checks if not c.get("ok")]
    return {"ok": not errors, "repo": str(repo), "main": main,
            "copies": checks, "errors": [e for e in errors if e]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path,
                        default=Path(__file__).resolve().parents[1])
    parser.add_argument("--remote", default="main")
    parser.add_argument("--offline", action="store_true", help="Skip git fetch")
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--copy", action="append", default=[], help="Extra install path")
    parser.add_argument("--no-codex", action="store_true")
    parser.add_argument("--no-antigravity", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = run(args.repo, args.remote, not args.offline, args.check_only,
                     args.copy, not args.no_codex, not args.no_antigravity)
    except (SyncError, OSError, subprocess.SubprocessError) as exc:
        report = {"ok": False, "stage": "sync", "error": str(exc)}
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=None if args.json else 2)
                     + "\n")
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
