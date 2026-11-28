"""Machine-readable provider routing over capabilities.json (no editor required)."""
import json
from pathlib import Path
import re

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "capabilities.json"
USABLE = ("passed", "partial")


class RoutingError(ValueError):
    pass


def load(path=None):
    path = Path(path) if path else DEFAULT_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise RoutingError(f"Cannot read capability matrix {path}: {exc}") from exc
    validate(data)
    return data


def validate(data):
    vocabulary = data.get("statusVocabulary") or []
    capabilities = data.get("capabilities") or []
    if not vocabulary or not capabilities:
        raise RoutingError("statusVocabulary and capabilities are required")
    ids = [p.get("id") for p in data.get("providers") or []]
    if len(ids) != len(set(ids)) or not all(ids):
        raise RoutingError("Provider ids must be present and unique")
    for provider in data["providers"]:
        statuses = provider.get("capabilities") or {}
        unknown = sorted(set(statuses) - set(capabilities))
        if unknown:
            raise RoutingError(f"{provider['id']}: unknown capabilities {unknown}")
        bad = sorted({s for s in statuses.values() if s not in vocabulary})
        if bad:
            raise RoutingError(f"{provider['id']}: invalid statuses {bad}")
    for route in data.get("routes") or []:
        if route.get("capability") not in capabilities:
            raise RoutingError(f"route capability {route.get('capability')!r} is not declared")
        for provider_id in route.get("providers") or []:
            if provider_id not in ids:
                raise RoutingError(f"route references unknown provider {provider_id!r}")


def engine_key(version):
    """Normalise 5.4.4 / (5, 4, 4) / {"MajorVersion":5,...} to '5.4'."""
    if version is None:
        return None
    if isinstance(version, dict):
        major, minor = version.get("MajorVersion"), version.get("MinorVersion")
        if major is None or minor is None:
            raise RoutingError("Build.version needs MajorVersion and MinorVersion")
        return f"{int(major)}.{int(minor)}"
    if isinstance(version, (tuple, list)):
        if len(version) < 2:
            raise RoutingError("Engine tuple needs at least major/minor")
        return f"{int(version[0])}.{int(version[1])}"
    match = re.match(r"^\s*(\d+)\.(\d+)", str(version))
    if not match:
        raise RoutingError(f"Unrecognised engine version {version!r}")
    return f"{match.group(1)}.{match.group(2)}"


def providers(model):
    return {p["id"]: p for p in model.get("providers") or []}


def status(model, provider_id, capability):
    try:
        return providers(model)[provider_id]["capabilities"].get(capability, "not-tested")
    except KeyError as exc:
        raise RoutingError(f"Unknown provider {provider_id!r}") from exc


def tested_engines(provider):
    return {str(t.get("engine")) for t in provider.get("tested") or [] if t.get("engine")}


def exact(provider, engine_version):
    """True only when this exact engine minor version was actually exercised."""
    wanted = engine_key(engine_version)
    return any(engine_key(t) == wanted for t in tested_engines(provider))


def route(model, engine_version, capability="editor"):
    """Ordered provider candidates for a capability on a concrete engine version."""
    if capability not in (model.get("capabilities") or []):
        raise RoutingError(f"Unknown capability {capability!r}")
    engine = engine_key(engine_version)
    candidates, excluded = [], []
    declared = next((r for r in model.get("routes") or []
                     if r.get("engine") == engine and r.get("capability") == capability), None)
    order = list(declared.get("providers") or []) if declared else []
    if not order:
        order = [p["id"] for p in model["providers"] if capability in p["capabilities"]]
    declared_order = list(order)
    # Keep diagnostics complete: every provider declaring the capability appears.
    order += [p["id"] for p in model["providers"]
              if p["id"] not in order and capability in p["capabilities"]]
    known = providers(model)
    for provider_id in order:
        provider = known.get(provider_id)
        if provider is None:
            continue
        state = provider["capabilities"].get(capability, "not-tested")
        entry = {"provider": provider_id, "title": provider.get("title", provider_id),
                 "status": state, "verified": exact(provider, engine), "engine": engine,
                 "in_declared_route": provider_id in declared_order,
                 "tested_engines": sorted(tested_engines(provider)),
                 "limitations": provider.get("limitations", [])}
        if state in USABLE and entry["verified"]:
            candidates.append(entry)
        else:
            if state in USABLE:
                entry["reason"] = f"能力为 {state}，但未在 {engine} 实测"
            else:
                entry["reason"] = f"能力状态 {state} 不能用于路由"
            excluded.append(entry)
    ranked = sorted(candidates, key=lambda c: (0 if c["status"] == "passed" else 1))
    unverified = [e for e in excluded if e["status"] in USABLE]
    return {"engine": engine, "capability": capability, "declared_route": bool(declared),
            "declared_reason": declared.get("reason") if declared else None,
            "candidates": ranked, "unverified": unverified,
            "excluded": [e for e in excluded if e["status"] not in USABLE],
            "selected": ranked[0]["provider"] if ranked else None,
            "explain": (f"{ranked[0]['provider']} ({ranked[0]['status']}, ver {engine})"
                        if ranked else f"没有在 {engine} 实测通过 {capability} 的提供方")}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--capability", default="editor")
    parser.add_argument("--matrix", type=Path)
    args = parser.parse_args()
    print(json.dumps(route(load(args.matrix), args.engine, args.capability),
                     ensure_ascii=True, indent=2))
