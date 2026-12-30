"""Freeze source and scenario inputs without executing code from the selected ref."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

from scripts.build_harness.harness import config
from ..harness.step_control import validate_stop_after_step
from .fsutil import RUN_ID, builds_base, regular
from scripts.build_harness.harness.task_events import EVENT_ID, declared_names
from tasks import flag_rules

from .source import DEFAULT_EXCLUDES, capture_source, clone_tree, git_control_digest, tree_digest
from .sf_cli import NAME as TOKEN


def _token(value: str, field: str) -> str:
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise ValueError(f"Invalid {field}")
    return value


def _file(root: Path, name: str) -> Path:
    path = root / name
    if not path.is_file() or not regular(path):
        raise ValueError(f"Selected revision needs a regular {name}")
    return path


class InputError(ValueError):
    """A user-supplied setting is invalid. `field` names it for forms that need focus."""

    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def check_inputs(days, stop_after_step=None) -> None:
    """The one place the lifetime and stop-step rules live."""
    if type(days) is not int or not 1 <= days <= 30:
        raise InputError("days", "Lifetime (days) must be between 1 and 30")
    if stop_after_step is not None and (type(stop_after_step) is not int or stop_after_step < 1):
        raise InputError("stop_after_step", "stop_after_step must be a positive integer")


def _check_overrides(defaults: dict, overrides: dict) -> None:
    if not isinstance(overrides, dict):
        raise InputError("overrides", "Flag overrides must be a mapping")
    for key, value in overrides.items():
        if key not in defaults:
            raise InputError("overrides", f"Unknown project.custom setting: {key}")
        if type(value) is not type(defaults[key]):
            raise InputError("overrides", f"Wrong type for {key}, expected {type(defaults[key]).__name__}")


def resolve_flags(cci: dict, scenarios_doc: dict, scenario_id: str, overrides: dict):
    """Return (defaults, profile preset, preset plus overrides) with the build's own checks."""
    defaults = config.load_default_flags(cci)
    scenarios = config.load_scenarios(scenarios_doc)
    selected = [item for item in scenarios if item["scenario_id"] == scenario_id]
    if len(selected) != 1:
        raise ValueError(f"Expected one scenario named {scenario_id}, found {len(selected)}")
    preset = selected[0].get("flag_overrides", {})
    _check_overrides(defaults, preset)
    _check_overrides(defaults, overrides)
    return defaults, preset, {**preset, **overrides}


def step_names(root: Path) -> dict[int, str]:
    """Use the harness step parser for both admission and live pause requests."""
    steps = config.load_prepare_steps(config.load_cci(_file(root, "cumulusci.yml")))
    return {step.step_number: step.target_name for step in steps}


def resolve_scenario(root: Path, scenario_id: str, overrides: dict, days: int, run_id: str,
                     shape_override: str | None = None, stop_after_step: int | None = None,
                     no_stop_after_step: bool = False):
    """Use only data from the captured revision. The host provides the parsers."""
    if not isinstance(scenario_id, str) or not EVENT_ID.fullmatch(scenario_id):
        raise ValueError("Isolated scenario ID must start with a letter or digit and fit in 100 characters")
    check_inputs(days)
    cci = config.load_cci(_file(root, "cumulusci.yml"))
    steps = config.load_prepare_steps(cci)
    if not steps:
        raise ValueError("Missing prepare_rlm_org steps")
    path = _file(root, "scripts/build_harness/scenarios.json")
    scenarios_doc = json.loads(path.read_text(encoding="utf-8"))
    defaults, preset, merged = resolve_flags(cci, scenarios_doc, scenario_id, overrides)
    profile = next(item for item in scenarios_doc["scenarios"] if item["scenario_id"] == scenario_id)
    if "stop_after_step" in profile and (type(profile["stop_after_step"]) is not int or profile["stop_after_step"] < 1):
        raise ValueError(f"{scenario_id}: stop_after_step must be a positive integer")
    check_inputs(days, stop_after_step)
    if no_stop_after_step and stop_after_step is not None:
        raise ValueError("Choose either stop_after_step or no_stop_after_step")
    shape = _token(profile.get("org_shape") if shape_override is None else shape_override, "org shape")
    if shape not in cci.get("orgs", {}).get("scratch", {}):
        raise ValueError(f"Unknown scratch org shape: {shape}")
    flags = config.compose_flags(defaults, merged)
    rules = flag_rules.load_rules(_file(root, "config/flag_rules.yml"))
    result = flag_rules.check(flags, rules=rules)
    if result.failed:
        raise ValueError(flag_rules.report(result))

    # The harness truncates the *entire* alias at 60. Reserve its last 13
    # characters for the separator and normalized run suffix.
    prefix = _token(profile.get("org_alias_prefix") or f"harness-{scenario_id}", "alias prefix")
    scenario = {
        "scenario_id": scenario_id,
        "org_shape": shape,
        "org_alias_prefix": prefix[:47],
        "days": days,
        "flag_overrides": merged,
    }
    # CLI override is recorded in the isolated scenario, so old harnesses can
    # consume the same immutable job without inspecting host-side state.
    if no_stop_after_step and "stop_after_step" in profile:
        scenario["stop_after_step"] = None
    elif stop_after_step is not None:
        scenario["stop_after_step"] = stop_after_step
    elif "stop_after_step" in profile:
        scenario["stop_after_step"] = profile["stop_after_step"]
    selected_stop = scenario.get("stop_after_step")
    if selected_stop is not None:
        validate_stop_after_step(selected_stop, {step.step_number for step in steps})
    alias = config.alias_for_scenario(scenario, run_id)
    project = _token(cci["project"].get("name"), "project name")
    return scenario, {
        "scenario_id": scenario_id,
        "org_shape": shape,
        "org_alias": alias,
        "sf_alias": f"{project}__{alias}",
        "days": days,
        "planned_steps": len(steps),
        # The coordinator seals this evidence before exposing a checkout to Docker.
        # Completed jobs can validate results without retaining the entire clone.
        "build_inputs": {
            "targets": {str(step.step_number): step.target_name for step in steps},
            "names": sorted(declared_names(cci)),
            "scenario": scenario,
        },
        "scenario_overrides": preset,
        "job_overrides": overrides,
        "effective_flags": flags,
        "flag_report": flag_rules.report(result),
    }


def _json(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"


def check_host_alias(alias: str) -> str:
    """Allow simple Salesforce CLI aliases, distinct from login usernames."""
    if not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}", alias):
        raise ValueError("Use 1–60 letters, digits, dots, underscores or hyphens. Start with a letter or digit.")
    return alias


def _apply_host_alias(settings: dict, alias: str | None) -> None:
    # CCI owns the generated worker alias, including on older captured revisions.
    if alias is not None:
        settings["worker_sf_alias"] = settings["sf_alias"]
        settings["sf_alias"] = check_host_alias(alias)
        settings["host_alias_override"] = alias


def supports_step_control(directory, job):
    path = runner_path(directory, job) / "harness/step_control.py"
    return not path.is_symlink() and path.is_file()


def attempt_marker(directory, attempt, kind):
    if type(attempt) is not int or attempt < 1 or kind not in ("started", "exit"):
        raise ValueError("Invalid attempt marker")
    return directory / "work/.harness" / f"attempt-{attempt}.{kind}"


def runner_path(directory: Path, job: dict) -> Path:
    """Find the sealed runner, including jobs prepared before runner snapshots."""
    return directory / ("runner" if "runner_digest" in job else "source/scripts/build_harness")


def _capture_runner(stage: Path) -> dict:
    """Supply just the executable harness for revisions predating host signup.

    Keep the selected revision's source, scenarios, tasks and CCI settings intact.
    Never run or import code from that revision during preparation.
    """
    original = stage / "source/scripts/build_harness"
    if original.resolve() != original:
        raise ValueError("Build harness must be a regular directory")
    if (original / "isolated/host_adoption.py").is_file():
        return {}
    current = Path(__file__).resolve().parents[1]
    target = stage / "runner"
    for name in ("__init__.py", "harness.py", "harness/*.py", "isolated/__init__.py",
                 "isolated/host_adoption.py"):
        for file in current.glob(name):
            dest = target / file.relative_to(current)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)
    return {"runner_digest": tree_digest(target)}


def materialize_work(directory: Path, job: dict) -> None:
    """Overlay the compatible runner only in the disposable worker checkout."""
    work = directory / "work"
    clone_tree(directory / "source", work)
    if "runner_digest" not in job:
        return
    target = work / "scripts/build_harness"
    if target.resolve() != target:
        raise ValueError("Unsafe worker harness path")
    for item in runner_path(directory, job).iterdir():
        dest = target / item.name
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.exists():
            shutil.rmtree(dest)
        if item.is_dir():
            shutil.copytree(item, dest)
        else:
            shutil.copyfile(item, dest)


def _checkout_roots(source: Path) -> list[Path]:
    """The source repository plus every worktree Git lists for it."""
    roots = [source]
    try:
        out = subprocess.run(
            ["git", "-C", str(source), "worktree", "list", "--porcelain"],
            capture_output=True, text=True, timeout=30, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return roots
    for line in out.splitlines():
        if line.startswith("worktree "):
            roots.append(Path(line[9:]).resolve())
    return roots


def prepare_job(
    source: Path, jobs_dir: Path, *, scenario_id: str, dev_hub: str,
    ref: str | None = None, include_local: bool = False, days: int = 7,
    overrides: dict | None = None, shape: str | None = None,
    stop_after_step: int | None = None, no_stop_after_step: bool = False,
    exclude_file: Path | None = DEFAULT_EXCLUDES, host_alias: str | None = None,
) -> Path:
    """Publish only complete jobs. A failed capture never leaves a runnable job."""
    _token(dev_hub, "Dev Hub alias or username")
    if host_alias is not None:
        check_host_alias(host_alias)
    source, jobs_dir = source.resolve(strict=True), jobs_dir.resolve()
    if any(jobs_dir.is_relative_to(root) for root in _checkout_roots(source)):
        raise ValueError("Choose a jobs directory outside the source repository and its worktrees")
    jobs_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    # mkdir applies 0700 only to the last folder, but prune requires the whole
    # private artifact root to be owner-only.
    base = builds_base()
    if jobs_dir.is_relative_to(base):
        for folder in (jobs_dir, *jobs_dir.parents):
            if folder.is_relative_to(base):
                folder.chmod(0o700)
    run_id = f"run-{uuid.uuid4().hex}"
    target = jobs_dir / run_id
    stage = Path(tempfile.mkdtemp(dir=jobs_dir, prefix=".preparing-"))
    try:
        root = stage / "source"
        captured = capture_source(source, root, ref=ref, include_local=include_local, exclude_file=exclude_file)
        scenario, settings = resolve_scenario(root, scenario_id, overrides or {}, days, run_id, shape,
                                              stop_after_step, no_stop_after_step)
        _apply_host_alias(settings, host_alias)
        runner = _capture_runner(stage)
        if scenario.get("stop_after_step") is not None and not supports_step_control(stage, runner):
            raise ValueError("Captured revision does not support cooperative boundary stops")
        job = {
            "version": 1, "run_id": run_id, "source": captured,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "dev_hub": dev_hub, "shape_override": shape, **settings, **runner,
        }
        if "stop_after_step" in scenario:
            job["stop_after_step"] = scenario["stop_after_step"]
        (stage / "job.json").write_text(_json(job), encoding="utf-8")
        (stage / "scenario.json").write_text(_json({"scenarios": [scenario]}), encoding="utf-8")
        (stage / "effective-flags.yml").write_text(
            yaml.safe_dump(job["effective_flags"], sort_keys=True), encoding="utf-8"
        )
        stage.rename(target)
    except BaseException:
        shutil.rmtree(stage)
        raise
    return target


def validate_job(directory: Path) -> dict:
    """Reject a stale snapshot, edited scenario, or missing inputs before Docker starts."""
    root = directory / "source"
    if not (root / ".git").is_dir() or root.is_symlink() or (root / ".git").is_symlink():
        raise ValueError("Missing independent source clone")
    job = json.loads(_file(directory, "job.json").read_text(encoding="utf-8"))
    if (job["version"] != 1 or job["run_id"] != directory.name
            or not RUN_ID.fullmatch(directory.name)):
        raise ValueError("Job identity mismatch")
    _token(job["dev_hub"], "Dev Hub alias or username")
    if "runner_digest" in job:
        runner = runner_path(directory, job)
        if (runner.is_symlink() or (runner / ".git").exists()
                or any(item.is_symlink() for item in runner.rglob("*"))
                or tree_digest(runner) != job["runner_digest"]):
            raise ValueError("Captured runner changed. Prepare a new job.")
    source_record = job["source"]
    if tree_digest(root) != source_record["digest"]:
        raise ValueError("Captured source changed. Prepare a new job.")
    # New jobs seal Git execution controls separately from the worktree digest.
    # Older records remain readable and retain their original worktree-only seal.
    if ("git_digest" in source_record
            and git_control_digest(root) != source_record["git_digest"]):
        raise ValueError("Captured Git controls changed. Prepare a new job.")
    scenario, settings = resolve_scenario(
        root, job["scenario_id"], job["job_overrides"], job["days"], job["run_id"],
        job.get("shape_override"), job.get("stop_after_step"),
        "stop_after_step" in job and job.get("stop_after_step") is None,
    )
    _apply_host_alias(settings, job.get("host_alias_override"))
    if job.get("worker_sf_alias") != settings.get("worker_sf_alias"):
        raise ValueError("Worker alias differs from the captured configuration")
    if any(job[key] != value for key, value in settings.items()
           if key not in {"planned_steps", "build_inputs"} or key in job):
        raise ValueError("Job settings differ from the captured configuration")
    _validate_files(directory, scenario, settings["effective_flags"])
    job["planned_steps"] = settings["planned_steps"]
    return job


def _validate_files(directory: Path, scenario: dict, flags: dict) -> None:
    if _file(directory, "scenario.json").read_text(encoding="utf-8") != _json({"scenarios": [scenario]}):
        raise ValueError("Private scenario file changed")
    if _file(directory, "effective-flags.yml").read_text(encoding="utf-8") != yaml.safe_dump(
        flags, sort_keys=True
    ):
        raise ValueError("Effective flags file changed")


def validate_released_inputs(directory: Path, state: dict) -> dict:
    """Read sealed evidence only after successful disposal. Never authorizes execution."""
    raw = _file(directory, "job.json").read_bytes()
    job = json.loads(raw)
    if (state.get("source_released") is not True or not state.get("disposed_at")
            or state.get("retained") or state.get("cleanup_pending")
            or state.get("status") != "passed" or state.get("exit_code") != 0
            or state.get("verified") is not True or state.get("host_verified") is not True
            or state.get("readiness", {}).get("index") != "ready"
            or state.get("readiness", {}).get("scratch") is not True
            or state.get("run_id") != directory.name or job.get("run_id") != directory.name
            or state.get("host_alias") != job["sf_alias"]
            or state.get("job_digest") != hashlib.sha256(raw).hexdigest()
            or job["source"]["include_local"] or job["source"]["changed_files"]
            or state.get("source_commit") != job["source"]["commit"]):
        raise ValueError("Missing or inconsistent successful source release")
    _validate_files(directory, job["build_inputs"]["scenario"], job["effective_flags"])
    return job


def validate_scratch_steps(directory: Path, job: dict) -> list[str]:
    cci = config.load_cci(_file(directory / "source", "cumulusci.yml"))
    return check_scratch_steps(cci, job["effective_flags"], job["org_alias"])


def check_scratch_steps(cci: dict, flags: dict, alias: str) -> list[str]:
    """Return enabled scratch-only task/flow names, validating critical auth gates.

    This is config analysis only; it does not inspect or contact an org.
    """
    flows = cci.get("flows", {})
    if not isinstance(flows, dict) or "prepare_rlm_org" not in flows:
        raise ValueError("Missing prepare_rlm_org flow")

    found_guards = False
    enabled: list[str] = []
    required = {"fix_scratch_org_identity", "set_scratch_org_password"}
    seen_required: set[str] = set()
    visiting: set[str] = set()

    def visit(flow_name: str, inherited_scratch: bool = False) -> None:
        nonlocal found_guards
        if flow_name in visiting:
            return
        flow = flows.get(flow_name)
        if not isinstance(flow, dict):
            return
        visiting.add(flow_name)
        steps = flow.get("steps", {})
        if isinstance(steps, dict):
            for step in steps.values():
                if not isinstance(step, dict):
                    continue
                condition = step.get("when")
                scratch_guard = bool(condition and "org_config.scratch" in str(condition))
                if scratch_guard:
                    found_guards = True
                selected = config.evaluate_when(condition, flags, alias, org_is_scratch=True)
                non_scratch_selected = config.evaluate_when(condition, flags, alias, org_is_scratch=False)
                guarded = inherited_scratch or (scratch_guard and selected and not non_scratch_selected)
                if not selected:
                    continue
                target_type = "flow" if "flow" in step else "task" if "task" in step else None
                if target_type is None:
                    continue
                target = str(step[target_type])
                if target_type == "task":
                    if target in required and guarded:
                        seen_required.add(target)
                    if guarded and target not in enabled:
                        enabled.append(target)
                elif target_type == "flow":
                    if guarded and target not in enabled:
                        enabled.append(target)
                    visit(target, guarded)
        visiting.remove(flow_name)

    visit("prepare_rlm_org")
    if not found_guards:
        raise ValueError("No scratch guard recognized in prepare_rlm_org")
    missing = sorted(required - seen_required)
    if missing:
        raise ValueError("Missing enabled scratch identity/password gate(s): " + ", ".join(missing))
    return enabled
