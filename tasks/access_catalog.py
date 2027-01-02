"""Pure logic behind `report_org_access`: read what the flows mean to assign, read the access
catalog, and compare both with a snapshot of what an org offers. No CumulusCI, no network.

Why: docs/references/org-access-report.md.
"""
import ast
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

KINDS = ("license", "permission_set", "group")
TIERS = ("when_available", "implied", "ignored")

# The assignment tasks whose `api_names` state what a build assigns, and the kind each assigns.
ASSIGN_TASKS = {
    "assign_permission_set_licenses": "license",
    "assign_permission_sets": "permission_set",
    "assign_permission_set_groups": "group",
    "assign_permission_set_groups_tolerant": "group",
}

# A task registered under another name on one of these classes assigns too (the persona group task).
ASSIGN_CLASSES = {
    "AssignPermissionSetLicenses": "license",
    "AssignPermissionSets": "permission_set",
    "AssignPermissionSetGroups": "group",
    "AssignPermissionSetGroupsTolerant": "group",
    "GrantGuidedSellingAccess": "permission_set",   # its license and public group are not in its api_names
    "AssignPermissionSetsIfPresent": "permission_set",   # skips, with a warning, a set the org lacks
}

# The one of them that gives its sets and a license together or not at all.
GRANT_CLASS = "GrantGuidedSellingAccess"

# `assign_org_access` takes its names from a set in the catalog (its `access_set` option), and
# `recalculate_permission_set_groups` may too.
SET_CLASS = "AssignOrgAccess"
SET_OPTION = "access_set"

RUNNING_USER = "(running user)"

_FLAG = re.compile(r"project_config\.project__custom__([A-Za-z0-9_]+)")
_ORG = re.compile(r"org_config\.([A-Za-z_]+)")


class CatalogError(ValueError):
    """The catalog, a baseline or the flow definitions cannot be read as expected."""


# --- when: expressions -------------------------------------------------------------------------

class _Unknown:
    """A value the report cannot determine (a flag or org attribute it was not given)."""

    def __repr__(self):
        return "UNKNOWN"


UNKNOWN = _Unknown()


def _and(values):
    if any(v is False for v in values):
        return False
    return UNKNOWN if any(v is UNKNOWN for v in values) else True


def _or(values):
    if any(v is True for v in values):
        return True
    return UNKNOWN if any(v is UNKNOWN for v in values) else False


def _eval(node, names):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise ValueError(f"unsupported name {node.id}")
        return names[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        value = _eval(node.operand, names)
        return UNKNOWN if value is UNKNOWN else not value
    if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
        values = [_truth(_eval(v, names)) for v in node.values]
        return _and(values) if isinstance(node.op, ast.And) else _or(values)
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
        left, right = _eval(node.left, names), _eval(node.comparators[0], names)
        if left is UNKNOWN or right is UNKNOWN:
            return UNKNOWN
        return (left == right) if isinstance(node.ops[0], ast.Eq) else (left != right)
    raise ValueError(f"unsupported expression node {type(node).__name__}")


def _truth(value):
    return UNKNOWN if value is UNKNOWN else bool(value)


def evaluate_when(expression: Optional[str], flags: Dict[str, Any], org: Dict[str, Any]):
    """True, False or UNKNOWN for a flow step's `when:`.

    `flags` are the project's custom flags, `org` the org attributes an expression may read
    (`org_type`, `scratch`, `name`). A flag or attribute that was not supplied, or an expression
    outside the grammar the flows use (and/or/not, == and !=, literals), gives UNKNOWN: the
    report then says it could not tell, where a guess would hide a step.
    """
    if not expression or not str(expression).strip():
        return True
    if "__flag_" in str(expression) or "__org_" in str(expression):
        return UNKNOWN  # the placeholders below must not be spellable in the expression itself
    names: Dict[str, Any] = {}

    def flag(match):
        key = f"__flag_{match.group(1)}"
        names[key] = flags[match.group(1)] if match.group(1) in flags else UNKNOWN
        return key

    def attr(match):
        key = f"__org_{match.group(1)}"
        names[key] = org[match.group(1)] if match.group(1) in org else UNKNOWN
        return key

    rendered = _ORG.sub(attr, _FLAG.sub(flag, str(expression)))
    try:
        return _truth(_eval(ast.parse(rendered, mode="eval").body, names))
    except (SyntaxError, ValueError, TypeError):
        return UNKNOWN


# --- what the flows assign ---------------------------------------------------------------------

def _names(value, where: str) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (list, tuple)) or not all(isinstance(v, str) for v in value):
        raise CatalogError(f"{where}: api_names must be a list of names or a comma-separated string")
    return [v.strip() for v in value if v.strip()]


def _task_kind(task_name, tasks) -> Optional[str]:
    """The kind a task assigns, by its class where the project registers one, else by its name."""
    definition = (tasks or {}).get(task_name)
    class_path = definition.get("class_path") if isinstance(definition, dict) else None
    if class_path:
        return ASSIGN_CLASSES.get(str(class_path).rsplit(".", 1)[-1])
    return ASSIGN_TASKS.get(task_name)


def _class_name(task_name, tasks) -> str:
    definition = (tasks or {}).get(task_name)
    class_path = definition.get("class_path") if isinstance(definition, dict) else None
    return str(class_path or "").rsplit(".", 1)[-1]


def _step_assigns(task_name, options, tasks, sets, where) -> Tuple[Optional[str], List[str]]:
    """The kind and names one task step assigns: from its catalog set, else from its `api_names`."""
    definition = (tasks or {}).get(task_name)
    class_path = definition.get("class_path") if isinstance(definition, dict) else None
    if class_path and str(class_path).rsplit(".", 1)[-1] == SET_CLASS:
        set_name = options.get(SET_OPTION)
        if not isinstance(set_name, str) or set_name.strip() not in (sets or {}):
            raise CatalogError(f"{where}: {SET_OPTION} {set_name!r} is not a set in the access catalog")
        chosen = sets[set_name.strip()]
        return chosen["kind"], list(chosen["names"])
    kind = _task_kind(task_name, tasks)
    return kind, (_names(options.get("api_names"), where) if kind else [])


def collect_intent(flows: Dict[str, Any], root_flow: str, flags: Dict[str, Any],
                   org: Dict[str, Any], tasks: Optional[Dict[str, Any]] = None,
                   sets: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Every (kind, name, assignee) the root flow would assign, with whether its steps run.

    Walks `root_flow` and the flows it calls. A step's condition is its own `when:` only: a `when:`
    on a step that calls a flow is dropped, as CumulusCI drops it. A name assigned by several steps is active if any of them runs,
    undetermined if none runs but one could not be told, and otherwise off. `tasks` is the
    project's task section: a task registered there on one of the assignment classes counts, and
    its own options apply under the step's. `sets` is the catalog's sets (`load_sets`): a step
    of the set-driven task assigns the names of the set it names.
    """
    if root_flow not in flows:
        raise CatalogError(f"flow {root_flow!r} is not defined")
    found: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

    def walk(flow_name, trail):
        if flow_name in trail:
            raise CatalogError(f"flow {flow_name!r} calls itself: {' > '.join(trail + (flow_name,))}")
        steps = (flows.get(flow_name) or {}).get("steps") or {}
        for number, step in steps.items():
            if not isinstance(step, dict):
                continue
            if step.get("flow") and step["flow"] != "None":
                # CumulusCI reads `when:` on task steps only: one on a step that calls a flow is
                # dropped, so the called flow's steps run on their own conditions.
                if step["flow"] in flows:
                    walk(step["flow"], trail + (flow_name,))
                continue
            state = evaluate_when(step.get("when"), flags, org)
            definition = (tasks or {}).get(step.get("task"))
            own = definition.get("options") if isinstance(definition, dict) else None
            options = {**(own or {}), **(step.get("options") or {})}
            kind, names = _step_assigns(step.get("task"), options, tasks, sets, f"{flow_name}/{number}")
            if not kind:
                continue
            # user_alias may name several users, as a list or a comma-separated string: one
            # assignee each, as the assignment tasks read it.
            aliases = options.get("user_alias")
            if not isinstance(aliases, (list, tuple)):
                aliases = [] if aliases is None else [aliases]
            aliases = [part.strip() for item in aliases for part in str(item).split(",")]
            needed = str(options.get("license") or "").strip()   # without one the task fails, so nothing is left out
            grant = ({"license": needed, "sets": names}
                     if needed and _class_name(step.get("task"), tasks) == GRANT_CLASS else None)
            assignees = list(dict.fromkeys(a for a in aliases if a)) or [RUNNING_USER]
            for name in names:
                for assignee in assignees:
                    entry = found.setdefault((kind, name, assignee), {
                        "kind": kind, "name": name, "assignee": assignee, "runs": False, "steps": [], "grants": []})
                    entry["runs"] = _or([entry["runs"], state])
                    if state is not False:
                        entry["grants"].append(grant)
                    if f"{flow_name}/{number}" not in entry["steps"]:
                        entry["steps"].append(f"{flow_name}/{number}")
    walk(root_flow, ())
    return sorted(found.values(), key=lambda e: (e["kind"], e["name"].lower(), e["assignee"]))


# --- the catalog -------------------------------------------------------------------------------

def load_catalog(data: Any) -> Dict[str, Dict[str, Dict[str, str]]]:
    """Validate the parsed catalog file. Returns {kind: {name: {"tier", "reason"}}}."""
    if not isinstance(data, dict) or data.get("version") != 1:
        raise CatalogError("access catalog must be a mapping with `version: 1`")
    unknown = sorted(set(data) - {"version", "sets", *TIERS})
    if unknown:
        raise CatalogError(f"access catalog has unknown keys: {', '.join(unknown)}")
    out: Dict[str, Dict[str, Dict[str, str]]] = {k: {} for k in KINDS}
    for tier in TIERS:
        blocks = data.get(tier, [])
        if not isinstance(blocks, list):
            raise CatalogError(f"access catalog `{tier}` must be a list of blocks")
        for block in blocks:
            if not isinstance(block, dict) or block.get("kind") not in KINDS:
                raise CatalogError(f"access catalog `{tier}` block needs kind: one of {', '.join(KINDS)}")
            reason = block.get("reason")
            if not isinstance(reason, str) or not reason.strip():
                raise CatalogError(f"access catalog `{tier}` block of kind {block['kind']} needs a reason")
            names = block.get("names")
            if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
                raise CatalogError(f"access catalog `{tier}` block of kind {block['kind']} needs a list of names")
            for name in names:
                name = name.strip()
                if name in out[block["kind"]]:
                    raise CatalogError(
                        f"access catalog lists {block['kind']} {name} twice "
                        f"({out[block['kind']][name]['tier']} and {tier})")
                out[block["kind"]][name] = {"tier": tier, "reason": reason.strip()}
    return out


def load_sets(data: Any, catalog) -> Dict[str, Dict[str, Any]]:
    """Validate the catalog file's `sets`. Returns {set name: {"kind", "names"}}.

    A set is the list of names one assignment step assigns. A name in a set is required unless the
    catalog lists it as when_available; one the catalog calls implied or ignored cannot be in a set.
    """
    raw = data.get("sets") if isinstance(data, dict) else None
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise CatalogError("access catalog `sets` must be a mapping of set name to {kind, names}")
    out: Dict[str, Dict[str, Any]] = {}
    for set_name, body in raw.items():
        if not isinstance(set_name, str) or not set_name.strip():
            raise CatalogError(f"access catalog set name {set_name!r} must be text")
        if not isinstance(body, dict) or body.get("kind") not in KINDS:
            raise CatalogError(f"access catalog set {set_name} needs kind: one of {', '.join(KINDS)}")
        unknown = sorted(set(body) - {"kind", "names"})
        if unknown:
            raise CatalogError(f"access catalog set {set_name} has unknown keys: {', '.join(unknown)}")
        names = body.get("names")
        if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
            raise CatalogError(f"access catalog set {set_name} needs a list of names")
        names = [n.strip() for n in names]
        repeated = sorted({n for n in names if names.count(n) > 1})
        if repeated:
            raise CatalogError(f"access catalog set {set_name} lists a name twice: {', '.join(repeated)}")
        for name in names:
            tier = catalog[body["kind"]].get(name, {}).get("tier")
            if tier in ("implied", "ignored"):
                raise CatalogError(f"access catalog set {set_name} assigns {name}, which the catalog lists as {tier}")
        key = set_name.strip()
        if key in out:   # two keys that differ only in surrounding spaces would overwrite one another
            raise CatalogError(f"access catalog defines the set {key} twice")
        out[key] = {"kind": body["kind"], "names": names}
    return out


# --- assigning a set ---------------------------------------------------------------------------

def bare_name(name: str) -> str:
    """A name without its namespace prefix: `ns__Name` is `Name`."""
    return name.split("__", 1)[1] if "__" in name else name


def plan_assignments(kind: str, names: List[str], catalog, available: Dict[str, Dict[str, Any]],
                     users: List[Tuple[str, str]], held: Dict[str, Iterable[str]]) -> Dict[str, List[Any]]:
    """Decide, for one set and its users, what to insert and what to leave.

    `available` is the org's items of that kind keyed by identity, each with `id` and `name`;
    `users` is (label, user id) pairs; `held` maps a user id to the record ids it already holds.
    Returns `assign` (one row per insert), `held` (already there), `skipped` (when_available names
    the org lacks) and `missing` (required names the org lacks).
    """
    plan: Dict[str, List[Any]] = {"assign": [], "held": [], "skipped": [], "missing": []}
    for name in names:
        identities = resolve_name(name, available)
        if not identities:
            tier = catalog[kind].get(name, {}).get("tier")
            plan["skipped" if tier == "when_available" else "missing"].append(name)
            continue
        for label, user_id in users:
            have = set(held.get(user_id) or ())
            rows = [{"name": name, "identity": key, "record_id": available[key]["id"],
                     "user": label, "user_id": user_id} for key in identities]
            already = [row for row in rows if row["record_id"] in have]
            # Holding any item the name stands for satisfies it, as the report reads it: the others
            # (same name, another namespace) are then left alone, not granted on top.
            plan["held"].extend(already)
            if not already:
                plan["assign"].extend(rows)
    return plan


# --- the report --------------------------------------------------------------------------------

def _state(entry, snapshot, catalog):
    kind, name, assignee = entry["kind"], entry["name"], entry["assignee"]
    available = snapshot["available"][kind]
    if entry["runs"] is False:
        return "flag_off"
    if entry["runs"] is UNKNOWN:
        return "undetermined"
    identities = resolve_name(name, available)
    if not identities:
        tier = catalog[kind].get(name, {}).get("tier")
        return "skipped_absent" if tier == "when_available" else "missing"
    assigned = snapshot["assigned"].get(assignee)
    if assigned is None:
        return "no_such_user"
    # Per user, as the assign task decides it: each user of a shared alias must hold one of the
    # items the name stands for, and they need not hold the same one.
    if all(any(identity in holder[kind] for identity in identities) for holder in assigned.get("each") or [assigned]):
        return "assigned"
    seats = snapshot["available"]["license"]
    # Per user, as the assign task meets it: a user who lacks the name is blocked when every item
    # it stands for needs a full license that user does not already hold (a held one costs no new
    # seat). A seat state needs every such user blocked; one who could be assigned is not_assigned.
    lacking = [holder for holder in assigned.get("each") or [assigned]
               if not any(key in holder[kind] for key in identities)]

    # Left out only when every step that runs for the name leaves the users out: a plain step would assign it.
    left_out = [grant and _grant_left_out(grant, lacking, snapshot["available"], catalog)
                for grant in entry.get("grants") or ()]
    if left_out and all(left_out):
        return left_out[0]

    def blocked(holder):
        options = [[name]] if kind == "license" else [available[key].get("licenses") or () for key in identities]
        return all(any(_no_free_seat(seats.get(lic)) and lic not in holder["license"] for lic in needed)
                   for needed in options)

    if lacking and all(blocked(holder) for holder in lacking):
        # As the assign task reads it: a when_available name with no free seat is a skip.
        tier = catalog[kind].get(name, {}).get("tier")
        return "skipped_no_seat" if tier == "when_available" else "no_seat"
    return "not_assigned"


def _grant_left_out(grant, lacking, available, catalog) -> Optional[str]:
    """Why the all-or-nothing task leaves these users out, as a state, or None when it would not.

    It passes with a warning when the org lacks the license or a when_available set, or has no free seat.
    So each of its sets reads as skipped then, not only the one that needs the license.
    """
    needed = grant["license"]
    if needed not in available["license"] or any(
            catalog["permission_set"].get(name, {}).get("tier") == "when_available"
            and not resolve_name(name, available["permission_set"]) for name in grant["sets"]):
        return "skipped_absent"
    if _no_free_seat(available["license"][needed]) and all(needed not in holder["license"] for holder in lacking):
        return "skipped_no_seat"
    return None


def _no_free_seat(seats) -> bool:
    return bool(seats) and seats.get("total") is not None and seats.get("used") is not None \
        and seats["total"] - seats["used"] <= 0


def identity(name: str, namespace: Optional[str]) -> str:
    """How a permission set or group is keyed: its name, prefixed with its namespace when it has one."""
    return f"{namespace}__{name}" if namespace else name


def resolve_name(name: str, available: Dict[str, Dict[str, Any]]) -> List[str]:
    """The identities on the org a name in a flow or the catalog stands for.

    A name is matched as written first, which is the item with no namespace, or a name written with
    its prefix. Only when the org has none of that spelling does it stand for the namespaced items
    of that name, so holding a packaged item cannot pass for holding the local one.
    """
    if name in available:
        return [name]
    return sorted(key for key, meta in available.items() if meta.get("name") == name)


def build_report(intent: Iterable[Dict[str, Any]], catalog, snapshot: Dict[str, Any],
                 sets: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Compare what the flows assign with what the org offers and what the users hold.

    snapshot: {"available": {kind: {identity: {...}}}, "platform": {kind: [identities the platform
               owns]}, "assigned": {assignee: {kind: [identities]}}}; an assignee that is an alias
               several users share also has "each", one {kind: [identities]} per user. See `identity`; an entry of
               "available" may carry "name", its name without the namespace, and for a permission set or
               group "licenses", the permission set licenses it needs.
    """
    items = []
    named = {k: set() for k in KINDS}
    for entry in intent:
        named[entry["kind"]].add(entry["name"])
        named[entry["kind"]].update(resolve_name(entry["name"], snapshot["available"][entry["kind"]]))
        items.append({"kind": entry["kind"], "name": entry["name"], "assignee": entry["assignee"],
                      "state": _state(entry, snapshot, catalog), "steps": entry["steps"]})
    unnamed = {}
    for kind in KINDS:
        judged = {key for name, meta in catalog[kind].items() if meta["tier"] in ("implied", "ignored")
                  for key in [name, *resolve_name(name, snapshot["available"][kind])]}
        unnamed[kind] = sorted(
            name for name in snapshot["platform"][kind] if name not in named[kind] and name not in judged)
    named_as_written = {k: {e["name"] for e in items if e["kind"] == k} for k in KINDS}
    # A set (load_sets) is what a step assigns, so a name in one is not stale when the step that
    # names its set is under another flow than the one walked (an on-demand flow, for example).
    for body in (sets or {}).values():
        named_as_written[body["kind"]].update(body["names"])
    stale = sorted(
        f"{kind}:{name}" for kind in KINDS for name, meta in catalog[kind].items()
        if meta["tier"] == "when_available" and name not in named_as_written[kind])
    counts: Dict[str, int] = {}
    for item in items:
        counts[item["state"]] = counts.get(item["state"], 0) + 1
    return {"items": items, "counts": dict(sorted(counts.items())), "unnamed_available": unnamed,
            "catalog_names_no_step_assigns": stale}


ATTENTION_STATES = ("missing", "not_assigned", "no_seat", "no_such_user")


def attention(report: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The items a person should look at: a step ran, and the name is not held."""
    return [i for i in report["items"] if i["state"] in ATTENTION_STATES]


# --- the baseline ------------------------------------------------------------------------------

def to_baseline(report: Dict[str, Any], label: str) -> Dict[str, Any]:
    return {
        "version": 1,
        "label": label,
        "skipped_absent": sorted({f"{i['kind']}:{i['name']}" for i in report["items"] if i["state"] == "skipped_absent"}),
        "skipped_no_seat": sorted({f"{i['kind']}:{i['name']}" for i in report["items"] if i["state"] == "skipped_no_seat"}),
        "unnamed_available": {k: list(report["unnamed_available"][k]) for k in KINDS},
    }


def compare_baseline(report: Dict[str, Any], baseline: Any) -> Dict[str, List[str]]:
    """What differs from a saved baseline. Empty lists mean the org matches it."""
    if not isinstance(baseline, dict) or baseline.get("version") != 1:
        raise CatalogError("access baseline must be a mapping with `version: 1`")
    saved = baseline.get("unnamed_available")
    if not isinstance(saved, dict) or not all(isinstance(saved.get(k), list) for k in KINDS):
        raise CatalogError("access baseline needs unnamed_available lists for license, permission_set and group")
    if not isinstance(baseline.get("skipped_absent"), list):
        raise CatalogError("access baseline needs a skipped_absent list")
    now = to_baseline(report, "")
    new, gone = [], []
    for kind in KINDS:
        before, after = set(saved[kind]), set(now["unnamed_available"][kind])
        new += [f"{kind}:{n}" for n in sorted(after - before)]
        gone += [f"{kind}:{n}" for n in sorted(before - after)]
    before, after = set(baseline["skipped_absent"]), set(now["skipped_absent"])
    diff = {"new_unnamed": new, "no_longer_unnamed": gone,
            "newly_skipped": sorted(after - before), "no_longer_skipped": sorted(before - after),
            "newly_without_seat": [], "no_longer_without_seat": []}
    # Optional: a baseline saved before the key existed says nothing about seats, so nothing is compared.
    if "skipped_no_seat" in baseline:
        if not isinstance(baseline["skipped_no_seat"], list):
            raise CatalogError("access baseline's skipped_no_seat must be a list")
        before, after = set(baseline["skipped_no_seat"]), set(now["skipped_no_seat"])
        diff["newly_without_seat"], diff["no_longer_without_seat"] = sorted(after - before), sorted(before - after)
    return diff


def differs(diff: Dict[str, List[str]]) -> bool:
    return any(diff.values())
