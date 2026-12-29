"""Freeze source and scenario inputs without executing code from the selected ref."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml

from scripts.build_harness.harness import config
from tasks import flag_rules

from .source import DEFAULT_EXCLUDES, capture_source, tree_digest


def _token(value: str, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.@+-]*", value):
        raise ValueError(f"Invalid {field}")
    return value


def _file(root: Path, name: str) -> Path:
    path = root / name
    if not path.is_file() or path.resolve() != path:
        raise ValueError(f"Selected revision needs a regular {name}")
    return path


def _check_overrides(defaults: dict, overrides: dict) -> None:
    if not isinstance(overrides, dict):
        raise ValueError("Flag overrides must be a mapping")
    for key, value in overrides.items():
        if key not in defaults:
            raise ValueError(f"Unknown project.custom setting: {key}")
        if type(value) is not type(defaults[key]):
            raise ValueError(f"Wrong type for {key}, expected {type(defaults[key]).__name__}")


def resolve_scenario(root: Path, scenario_id: str, overrides: dict, days: int, run_id: str,
                     shape_override: str | None = None):
    """Use only data from the captured revision. The host provides the parsers."""
    if type(days) is not int or not 1 <= days <= 30:
        raise ValueError("Lifetime must be between 1 and 30 days")
    cci = config.load_cci(_file(root, "cumulusci.yml"))
    steps = config.load_prepare_steps(cci)
    if not steps:
        raise ValueError("Missing prepare_rlm_org steps")
    defaults = config.load_default_flags(cci)
    path = _file(root, "scripts/build_harness/scenarios.json")
    scenarios = config.load_scenarios(json.loads(path.read_text(encoding="utf-8")))
    selected = [item for item in scenarios if item["scenario_id"] == scenario_id]
    if len(selected) != 1:
        raise ValueError(f"Expected one scenario named {scenario_id}, found {len(selected)}")
    profile = selected[0]
    shape = _token(profile.get("org_shape") if shape_override is None else shape_override, "org shape")
    if shape not in cci.get("orgs", {}).get("scratch", {}):
        raise ValueError(f"Unknown scratch org shape: {shape}")
    preset = profile.get("flag_overrides", {})
    _check_overrides(defaults, preset)
    _check_overrides(defaults, overrides)
    merged = {**preset, **overrides}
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
    alias = config.alias_for_scenario(scenario, run_id)
    project = _token(cci["project"].get("name"), "project name")
    return scenario, {
        "scenario_id": scenario_id,
        "org_shape": shape,
        "org_alias": alias,
        "sf_alias": f"{project}__{alias}",
        "days": days,
        "planned_steps": len(steps),
        "scenario_overrides": preset,
        "job_overrides": overrides,
        "effective_flags": flags,
        "flag_report": flag_rules.report(result),
    }


def _json(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"


def prepare_job(
    source: Path, jobs_dir: Path, *, scenario_id: str, dev_hub: str,
    ref: str | None = None, include_local: bool = False, days: int = 7,
    overrides: dict | None = None, shape: str | None = None,
    exclude_file: Path | None = DEFAULT_EXCLUDES,
) -> Path:
    """Publish only complete jobs. A failed capture never leaves a runnable job."""
    _token(dev_hub, "Dev Hub alias or username")
    source, jobs_dir = source.resolve(strict=True), jobs_dir.resolve()
    if jobs_dir.is_relative_to(source) or any(
        (p / ".git").exists() for p in (jobs_dir, *jobs_dir.parents)
    ):
        raise ValueError("Choose a jobs directory outside all checkouts")
    jobs_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    run_id = f"run-{uuid.uuid4().hex}"
    target = jobs_dir / run_id
    stage = Path(tempfile.mkdtemp(dir=jobs_dir, prefix=".preparing-"))
    try:
        root = stage / "source"
        captured = capture_source(source, root, ref=ref, include_local=include_local, exclude_file=exclude_file)
        scenario, settings = resolve_scenario(root, scenario_id, overrides or {}, days, run_id, shape)
        job = {
            "version": 1, "run_id": run_id, "source": captured,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "dev_hub": dev_hub, "shape_override": shape, **settings,
        }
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
            or not re.fullmatch(r"run-[0-9a-f]{32}", directory.name)):
        raise ValueError("Job identity mismatch")
    _token(job["dev_hub"], "Dev Hub alias or username")
    if tree_digest(root) != job["source"]["digest"]:
        raise ValueError("Captured source changed. Prepare a new job.")
    scenario, settings = resolve_scenario(
        root, job["scenario_id"], job["job_overrides"], job["days"], job["run_id"],
        job.get("shape_override"),
    )
    if any(job[key] != value for key, value in settings.items()
           if key != "planned_steps" or key in job):
        raise ValueError("Job settings differ from the captured configuration")
    if _file(directory, "scenario.json").read_text(encoding="utf-8") != _json({"scenarios": [scenario]}):
        raise ValueError("Private scenario file changed")
    if _file(directory, "effective-flags.yml").read_text(encoding="utf-8") != yaml.safe_dump(
        settings["effective_flags"], sort_keys=True
    ):
        raise ValueError("Effective flags file changed")
    job["planned_steps"] = settings["planned_steps"]
    return job
