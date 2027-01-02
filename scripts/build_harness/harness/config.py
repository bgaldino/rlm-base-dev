from __future__ import annotations

import ast
import copy
from contextlib import contextmanager
import tempfile
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from scripts.build_harness.harness.io import ensure_dir, load_json

# Repo-root anchored paths shared by both the CLI (`harness.py`) and the TUI
# runner. Kept here (rather than in the CLI script) so the TUI can import them
# without depending on the CLI module.
ROOT = Path(__file__).resolve().parents[3]
CCI_FILE = ROOT / "cumulusci.yml"
DEFAULT_SCENARIOS_FILE = ROOT / "scripts" / "build_harness" / "scenarios.json"
DEFAULT_OUTPUT_ROOT = ROOT / ".harness" / "runs"

# The flow a scenario runs: the full build, or the repairs an org needs after it is
# created from a scratch org snapshot (`run --snapshot`).
BUILD_FLOW = "prepare_rlm_org"
SNAPSHOT_FLOW = "prepare_snapshot_org"
# Step settings the runners cannot pass on: both start each step as its own
# `cci flow|task run <name>` command, so these would be dropped silently. (`checks`, the one
# other step setting, only feeds MetaDeploy plans and does nothing in a flow run.)
UNSUPPORTED_STEP_KEYS = ("options", "ignore_failure", "ui_options")
# Written into the workspace root; the scenario's org shape points at it.
SNAPSHOT_DEFINITION_FILENAME = "snapshot-scratch-def.json"


@dataclass
class Step:
    step_number: int
    target_type: str  # flow or task
    target_name: str
    when: Optional[str]


def load_cci(cci_file: Path) -> Dict[str, Any]:
    with cci_file.open("r", encoding="utf-8") as handle:
        try:
            data = yaml.safe_load(handle)
        except yaml.YAMLError as exc:
            raise ValueError(f"Failed to parse {cci_file}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{cci_file} did not parse as a YAML mapping (got {type(data).__name__})")
    return data


def project_name(cci: Dict[str, Any]) -> str:
    """The CumulusCI project's name, which starts the Salesforce CLI alias of its scratch orgs."""
    return str((cci.get("project") or {}).get("name") or "rlm-base")


def load_default_flags(cci: Dict[str, Any]) -> Dict[str, Any]:
    custom = cci.get("project", {}).get("custom", {})
    if not isinstance(custom, dict):
        raise ValueError("project.custom missing or invalid in cumulusci.yml")
    return custom


def load_prepare_steps(cci: Dict[str, Any], flow_name: str = BUILD_FLOW) -> List[Step]:
    flow = cci.get("flows", {}).get(flow_name, {})
    steps = flow.get("steps", {})
    if not isinstance(steps, dict):
        raise ValueError(f"flows.{flow_name}.steps missing or invalid")
    if not steps and flow_name == SNAPSHOT_FLOW:
        # An empty list would report an unrepaired snapshot org as a success.
        raise ValueError(f"flows.{flow_name} has no steps")

    parsed: List[Step] = []
    for raw_number, raw_step in steps.items():
        if not isinstance(raw_step, dict):
            raise ValueError(f"Invalid step config for {raw_number}: expected object")

        target_type = "flow" if "flow" in raw_step else "task" if "task" in raw_step else None
        if target_type is None:
            raise ValueError(f"Step {raw_number} missing flow/task target")

        unsupported = [key for key in UNSUPPORTED_STEP_KEYS if key in raw_step]
        if unsupported:
            advice = "Wrap the step in a flow that sets it, and run that flow here instead."
            if target_type == "flow" and "ignore_failure" in unsupported:
                # In a wrapper it would pass this loader and still not work.
                ignored = "CumulusCI ignores ignore_failure on a flow step: set it on the task steps inside that flow."
                advice = ignored if unsupported == ["ignore_failure"] else f"{advice} {ignored}"
            raise ValueError(
                f"{flow_name} step {raw_number} ({raw_step[target_type]}) sets {', '.join(unsupported)}. The build "
                "harness and the TUI run each step as its own command and cannot apply that. "
                f"{advice}"
            )

        parsed.append(
            Step(
                step_number=int(raw_number),
                target_type=target_type,
                target_name=str(raw_step[target_type]),
                when=raw_step.get("when"),
            )
        )

    return sorted(parsed, key=lambda item: item.step_number)


# --- safe evaluator for cumulusci.yml `when:` expressions ---------------------
#
# The ``when:`` mini-language we observe in cumulusci.yml today is small:
#   - flag references:  project_config.project__custom__<flag>
#   - org references:   org_config.scratch, org_config.name
#   - boolean ops:      and, or, not, parens
#   - equality:         == / != against string or boolean literals
#
# We render the references as Python literals (True/False/'name'), then parse
# the result as a Python expression (mode='eval') and walk the AST manually,
# allowing only the node types listed below. Anything else (function calls,
# attribute access, subscripts, lambdas, comprehensions, imports) is rejected
# and ``evaluate_when`` falls back to its defensive default.
#
# This replaces an earlier implementation that used ``eval(rendered, {"__builtins__": {}}, {})``.
# The sandbox there was real but narrow: a hostile string that survived the
# regex substitution stage could still construct ``str.__class__`` chains and
# escape. The AST walker eliminates that path entirely by refusing to evaluate
# anything except the documented grammar.
_ALLOWED_BOOL_OPS = (ast.And, ast.Or)
_ALLOWED_UNARY_OPS = (ast.Not,)
_ALLOWED_COMPARE_OPS = (ast.Eq, ast.NotEq)


def _safe_eval_when(node: ast.AST) -> Any:
    """Walk a ``when:`` AST allowing only the documented expression grammar.

    Raises ``ValueError`` on any unsupported node so the caller can apply the
    defensive ``return True`` default that CCI itself would give an unparseable
    ``when:``.
    """
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, _ALLOWED_UNARY_OPS):
        return not _safe_eval_when(node.operand)
    if isinstance(node, ast.BoolOp) and isinstance(node.op, _ALLOWED_BOOL_OPS):
        # We evaluate every operand before all()/any(); unlike Python's lazy
        # and/or, this is safe because the supported when-grammar is side-effect free.
        values = [_safe_eval_when(v) for v in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        return any(values)
    if isinstance(node, ast.Compare):
        if len(node.ops) != 1 or len(node.comparators) != 1:
            raise ValueError("only single-comparison expressions are supported")
        op = node.ops[0]
        if not isinstance(op, _ALLOWED_COMPARE_OPS):
            raise ValueError(f"disallowed compare op: {type(op).__name__}")
        left = _safe_eval_when(node.left)
        right = _safe_eval_when(node.comparators[0])
        return left == right if isinstance(op, ast.Eq) else left != right
    if isinstance(node, ast.Name):
        # Bare names should never reach here: project_config.* and
        # org_config.* are substituted to literals before parsing, and
        # True/False/None are parsed as ast.Constant in Python 3.8+.
        # If we see a Name node it's something we don't intend to allow.
        raise ValueError(f"disallowed name reference: {node.id}")
    raise ValueError(f"disallowed expression node: {type(node).__name__}")


def evaluate_when(
    expression: Optional[str],
    flags: Dict[str, Any],
    org_name: str,
    org_is_scratch: bool = True,
) -> bool:
    """Evaluate a CCI ``when:`` expression against the harness flag/org context.

    Returns ``True`` on the empty expression and on *any* parse or evaluation
    failure so a malformed ``when:`` does not silently skip a step (matches
    CCI's own behavior).
    """
    if not expression:
        return True

    rendered = expression
    rendered = re.sub(
        r"project_config\.project__custom__([A-Za-z0-9_]+)",
        lambda m: str(bool(flags.get(m.group(1), False))),
        rendered,
    )
    rendered = rendered.replace("org_config.scratch", str(org_is_scratch))
    rendered = rendered.replace("org_config.name", repr(org_name))
    try:
        tree = ast.parse(rendered, mode="eval")
        return bool(_safe_eval_when(tree.body))
    except (SyntaxError, ValueError, TypeError):
        return True


# A scenario_id is interpolated into filesystem paths (run_dir/scenarios/<id>)
# and org aliases, so restrict it to a safe, path-segment-free token.
_SCENARIO_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def load_scenarios(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    scenarios = payload.get("scenarios", [])
    if not scenarios:
        raise ValueError("Scenario file contains no scenarios")
    for scenario in scenarios:
        scenario_id = scenario.get("scenario_id")
        if not isinstance(scenario_id, str) or not _SCENARIO_ID_RE.match(scenario_id):
            raise ValueError(
                "Invalid scenario_id "
                f"{scenario_id!r}: must match {_SCENARIO_ID_RE.pattern} "
                "(letters, digits, '-', '_'; no path separators or '..')"
            )
        if not isinstance(scenario.get("in_matrix", True), bool):
            raise ValueError(f"{scenario_id}: in_matrix must be true or false")
    return scenarios


def select_scenarios(all_scenarios: List[Dict[str, Any]], requested: Optional[List[str]]) -> List[Dict[str, Any]]:
    if not requested:
        # A profile (in_matrix false) is built only when named.
        matrix = [item for item in all_scenarios if item.get("in_matrix", True)]
        if not matrix:
            raise ValueError("Every scenario in the file has in_matrix false; name one with --scenario")
        return matrix
    index = {item["scenario_id"]: item for item in all_scenarios}
    missing = [scenario_id for scenario_id in requested if scenario_id not in index]
    if missing:
        raise ValueError(f"Unknown scenario_id(s): {', '.join(sorted(missing))}")
    return [index[scenario_id] for scenario_id in requested]


def compose_flags(default_flags: Dict[str, Any], overrides: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(default_flags)
    merged.update(overrides or {})
    return merged


def alias_for_scenario(scenario: Dict[str, Any], run_id: str) -> str:
    prefix = scenario.get("org_alias_prefix") or f"harness-{scenario['scenario_id']}"
    compact = run_id.replace("run-", "").lower()[-12:]
    return f"{prefix}-{compact}"[:60]


_SCENARIO_CCI_BANNER = (
    "# AUTO-GENERATED by scripts/build_harness — do not edit by hand.\n"
    "#\n"
    "# This file is a per-scenario snapshot of the repo-root cumulusci.yml with\n"
    "# the scenario's flag_overrides applied to project.custom. It is rewritten\n"
    "# on every harness run inside the scenario's per-run workspace under\n"
    "# .harness/ (.harness/runs/<run-id>/... for the CLI, .harness/tui-runs/...\n"
    "# for the TUI), at scenarios/<scenario-id>/cci_project/. The workspace is\n"
    "# removed when the run completes successfully and retained on failure (and\n"
    "# for resumable runs) so the artifacts can be inspected. Robot output\n"
    "# (robot/rlm-base/results) is a link to robot_results/ beside this\n"
    "# workspace. The CLI always keeps it; the TUI keeps it unless the build\n"
    "# succeeds.\n"
    "#\n"
    "# Differences from the source cumulusci.yml that are EXPECTED:\n"
    "# - YAML anchors (&name / *name) are inlined as their resolved values.\n"
    "# - Comments are stripped.\n"
    "# - project.custom is replaced wholesale with the scenario's effective_flags.\n"
    "# - In a `run --snapshot` workspace, the scenario's org shape points at the\n"
    "#   generated snapshot-scratch-def.json.\n"
    "# These are parse-time-only effects of regenerating from a Python dict and\n"
    "# do not change the values that CCI loads at runtime. For the source of\n"
    "# truth (with comments and anchors), edit the repo-root cumulusci.yml.\n"
    "#\n"
)


# Every Robot-backed CCI task writes under ``<project root>/robot/rlm-base/results``
# (the ``outputdir`` option in cumulusci.yml and each wrapper's
# DEFAULT_OUTPUT_DIR). When ``robot/`` was a symlink to the shared repo, two
# concurrent harness runs wrote the same output.xml, which corrupted it and
# failed the step with exit 252 although its tests had passed.
ROBOT_RESULTS_RELPATH = Path("rlm-base") / "results"
ROBOT_RESULTS_DIRNAME = "robot_results"


def _copy_robot_tree(source: Path, destination: Path, results_dir: Path) -> None:
    """Copy ``robot/`` into a workspace and give it this run's own results folder.

    The repo's ``robot/rlm-base/results`` (untracked, often 100MB+ of old logs)
    is not copied. Instead ``destination/rlm-base/results`` is a symlink to
    ``results_dir``, a sibling of ``cci_project/``, so Robot output is private
    to the run and outlives ``cleanup_scenario_project_root`` and the clean
    rebuild on resume. Callers decide whether to keep ``results_dir``.
    """
    source_results = source / ROBOT_RESULTS_RELPATH

    def _ignore(directory: str, names: List[str]) -> List[str]:
        ignored = [name for name in names if name == "__pycache__"]
        if Path(directory) == source_results.parent and source_results.name in names:
            ignored.append(source_results.name)
        return ignored

    shutil.copytree(source, destination, ignore=_ignore)
    ensure_dir(results_dir)
    link = destination / ROBOT_RESULTS_RELPATH
    ensure_dir(link.parent)
    os.symlink(results_dir, link, target_is_directory=True)


def snapshot_scratch_definition(
    root: Path, base_cci: Dict[str, Any], org_shape: str, snapshot: str
) -> Dict[str, Any]:
    """The scratch definition that creates ``org_shape`` from a snapshot.

    The snapshot supplies the edition, features and release, and the platform refuses
    a definition that also names them. Settings are kept from the shape's own file,
    because a snapshot does not carry all of them (the Einstein platform and
    ExperienceBundle metadata switches come back off).
    """
    shape = ((base_cci.get("orgs") or {}).get("scratch") or {}).get(org_shape)
    if not isinstance(shape, dict) or not shape.get("config_file"):
        raise ValueError(f"orgs.scratch.{org_shape} has no config_file in cumulusci.yml")
    source = load_json(root / shape["config_file"])
    definition = {key: source[key] for key in ("orgName", "adminEmail", "settings") if key in source}
    definition["snapshot"] = snapshot
    return definition


def _materialize_worktree_git(root: Path, destination: Path) -> None:
    """Give CCI a directory at .git without pointing HEAD at the main checkout.

    Git reads shared metadata via commondir. CCI also opens config and refs
    directly, so expose those paths as in a regular checkout. Keep the index
    private: git status in the generated workspace may refresh it. Config and
    refs are shared with the live checkout for CCI discovery.
    """
    try:
        top, admin, shared = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel", "--git-dir", "--git-common-dir"],
            cwd=root, text=True, stderr=subprocess.DEVNULL, timeout=10,
        ).splitlines()
        # Both paths can be relative to cwd. Resolving them here also works
        # on Git versions that predate rev-parse --path-format=absolute.
        git_dir, common = (root / admin).resolve(), (root / shared).resolve()
        # Check the backlink too: a stale or copied .git file may still point
        # to a different, live worktree. Leave .git absent on any failure so
        # verify_project_flags blocks the build before contacting an org.
        backlink = (git_dir / "gitdir").read_text(encoding="utf-8").rstrip("\n")
        if (
            not Path(top).samefile(root)
            or git_dir.samefile(common)
            or (git_dir / backlink).resolve() != (root / ".git").resolve()
        ):
            return
        with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
            git = Path(temporary) / "git"
            git.mkdir()
            (git / "commondir").write_text(f"{common}\n", encoding="utf-8")
            shutil.copyfile(git_dir / "HEAD", git / "HEAD")
            if (git_dir / "index").is_file():
                shutil.copyfile(git_dir / "index", git / "index")
            for name in ("config", "refs", "packed-refs"):
                if (common / name).exists():
                    (git / name).symlink_to(common / name, target_is_directory=name == "refs")
            git.rename(destination)
    except (OSError, ValueError, subprocess.SubprocessError):
        return


@contextmanager
def org_command_root(root: Path):
    """Scope post-build CCI commands to the original checkout after scenario cleanup."""
    git = root / ".git"
    if git.is_symlink() or not (root / "cumulusci.yml").is_file():
        raise ValueError("Cannot identify this CCI project")
    if git.is_dir():
        yield root
        return
    with tempfile.TemporaryDirectory(prefix="rlm-cci-org-") as temporary:
        project = Path(temporary)
        _materialize_worktree_git(root, project / ".git")
        if not (project / ".git").is_dir():
            raise ValueError("Cannot verify this linked Git worktree")
        for item in root.iterdir():
            if item.name not in {".git", ".harness"}:
                (project / item.name).symlink_to(item, target_is_directory=item.is_dir())
        yield project


def prepare_scenario_project_root(
    root: Path,
    scenario_dir: Path,
    base_cci: Dict[str, Any],
    effective_flags: Dict[str, Any],
    org_shape: Optional[str] = None,
    snapshot: Optional[str] = None,
) -> Path:
    """Materialize a per-scenario cci_project workspace.

    A linked worktree gets a workspace-local ``.git`` directory. Other
    entries in ``root`` are symlinked into the workspace except for
    ``cumulusci.yml`` (which gets rewritten with this scenario's overrides),
    ``scripts/`` (which is *copied* — see comment below) and ``robot/``
    (copied without its results folder, which is pointed at a per-run
    ``robot_results/`` beside the workspace — see ``_copy_robot_tree``). The rewritten
    ``cumulusci.yml`` carries a banner header so an operator inspecting the
    file inside the per-run workspace (``.harness/runs/...`` for the CLI or
    ``.harness/tui-runs/...`` for the TUI) knows it is generated and where to
    make permanent changes.

    The workspace is rebuilt from a clean directory on every call so that a
    retained ``cci_project/`` from a prior failed/resumable run cannot leak
    stale entries (e.g. files since deleted from the source repo) into this run.

    With ``snapshot``, ``org_shape`` in the workspace's ``cumulusci.yml`` points at a
    generated definition that creates the org from that snapshot, so CumulusCI creates
    and tracks it like any other scratch org. The repo's own shape is untouched.
    """
    project_root = scenario_dir / "cci_project"
    # Clean rebuild: nothing in cci_project is run-state — it is regenerated
    # from source (symlinks to the live repo, a scripts/ copy, and the rewritten
    # cumulusci.yml) — so discarding any retained copy keeps builds deterministic.
    if project_root.is_symlink():
        project_root.unlink()
    elif project_root.exists():
        shutil.rmtree(project_root)
    ensure_dir(project_root)

    for item in root.iterdir():
        # Files the workspace writes itself: a link here would make that write land in the checkout.
        if item.name in {"cumulusci.yml", ".harness", SNAPSHOT_DEFINITION_FILENAME}:
            continue
        destination = project_root / item.name
        if item.name == ".git" and item.is_file():
            if not item.is_symlink():
                _materialize_worktree_git(root, destination)
            continue
        if item.name == "scripts" and item.is_dir():
            # scripts/ is a full copy (not a symlink) for path isolation, so a
            # resumed run picks up any script changes made since the prior run.
            shutil.copytree(item, destination)
            continue
        if item.name == "robot" and item.is_dir():
            _copy_robot_tree(item, destination, scenario_dir / ROBOT_RESULTS_DIRNAME)
            continue
        os.symlink(item, destination, target_is_directory=item.is_dir())

    cci_override = copy.deepcopy(base_cci)
    project = cci_override.setdefault("project", {})
    project["custom"] = effective_flags
    if snapshot is not None:
        definition = snapshot_scratch_definition(root, base_cci, str(org_shape), snapshot)
        (project_root / SNAPSHOT_DEFINITION_FILENAME).write_text(
            json.dumps(definition, indent=2) + "\n", encoding="utf-8"
        )
        shape = cci_override["orgs"]["scratch"][org_shape]
        shape["config_file"] = SNAPSHOT_DEFINITION_FILENAME
        # The org takes the snapshot's release; `--release` would contradict it.
        shape.pop("release", None)
    with (project_root / "cumulusci.yml").open("w", encoding="utf-8") as handle:
        handle.write(_SCENARIO_CCI_BANNER)
        yaml.safe_dump(cci_override, handle, sort_keys=False)
    return project_root


def cleanup_scenario_project_root(project_root: Path) -> Optional[str]:
    """Remove per-scenario cci_project workspace after a run."""
    if project_root.name != "cci_project":
        return f"Refusing to clean unexpected directory: {project_root}"
    if not project_root.exists():
        return None
    try:
        shutil.rmtree(project_root)
        return None
    except OSError as exc:
        return f"Failed to remove {project_root}: {exc}"


def parse_flag_comments(
    text: str, bool_flags: Dict[str, bool]
) -> Tuple[List[Tuple[str, List[str]]], Dict[str, str]]:
    """Group flags and descriptions consistently across local and isolated sources."""
    lines = text.splitlines()
    in_project = False
    in_custom = False
    project_indent = 0
    custom_indent = 0
    current_group = "Flags"
    grouped: List[Tuple[str, List[str]]] = []
    grouped_index: Dict[str, int] = {}
    flag_comments: Dict[str, str] = {}
    seen = set()

    for line in lines:
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))

        if not in_project:
            if re.match(r"^\s*project:\s*$", line):
                in_project = True
                project_indent = indent
            continue

        if in_project and not in_custom:
            if indent <= project_indent and stripped and not stripped.startswith("#") and not re.match(r"^\s*project:\s*$", line):
                break
            if re.match(r"^\s*custom:\s*$", line):
                in_custom = True
                custom_indent = indent
            continue

        if in_custom:
            if indent <= custom_indent and stripped and not stripped.startswith("#"):
                break
            if not stripped:
                continue
            # The first column-zero banner ends the feature section. Further
            # project.custom entries are shared task settings, including booleans.
            if indent == 0 and grouped and re.fullmatch(r"#-{3,}#", stripped):
                return grouped, flag_comments
            if stripped.startswith("#"):
                candidate = _normalize_group_comment(stripped)
                if candidate:
                    current_group = candidate
                continue

            key_match = re.match(r"^\s*([A-Za-z0-9_]+):", line)
            if not key_match:
                continue
            flag = key_match.group(1)
            if flag not in bool_flags or flag in seen:
                continue
            seen.add(flag)
            inline_comment = _extract_inline_comment(line)
            if inline_comment:
                flag_comments[flag] = inline_comment
            if current_group not in grouped_index:
                grouped_index[current_group] = len(grouped)
                grouped.append((current_group, []))
            grouped[grouped_index[current_group]][1].append(flag)

    # Include any bool flags not encountered in parsed section.
    remaining = [flag for flag in bool_flags.keys() if flag not in seen]
    if remaining:
        grouped.append(("Other Flags", remaining))
    return (grouped if grouped else [("Flags", list(bool_flags.keys()))], flag_comments)


def _normalize_group_comment(comment_line: str) -> str:
    """Turn project.custom comment headers into friendly group names."""
    text = comment_line.lstrip("#").strip()
    if not text:
        return ""
    # Remove decorative dash bars while preserving words.
    text = text.strip("─- ")
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    if re.search(r"[A-Za-z]", text) is None:
        return ""
    return text


def _extract_inline_comment(line: str) -> str:
    """Get inline YAML comment text from a key/value line."""
    if "#" not in line:
        return ""
    comment = line.split("#", 1)[1].strip()
    return re.sub(r"\s+", " ", comment)
