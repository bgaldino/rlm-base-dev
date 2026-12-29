#!/usr/bin/env python3
"""Offline smoke probe for an isolated parallel-build container.

This is mounted into a worker as ``/input/probe.py``. It deliberately performs no
Salesforce authentication or org operations; its only CCI invocation is the
read-only project flag check used by the build harness.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

MIN_SFDMU = (5, 6, 4)
PRIVATE_AUTH_DIRS = (".sf", ".sfdx", ".cumulusci")


def _cci_python() -> str:
    executable = shutil.which("cci")
    if not executable:
        _fail("CumulusCI executable was not found")
    python = str(Path(executable).resolve().parent / "python")
    if not Path(python).is_file():
        _fail("CumulusCI pipx Python was not found")
    return python


def _fail(message: str) -> None:
    raise RuntimeError(message)


def _run(command: list[str], *, cwd: Path | None = None, timeout: int = 60, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        command,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        _fail(f"Command failed ({result.returncode}): {command[0]} {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def _version_tuple(value: str) -> tuple[int, ...]:
    match = re.match(r"^(\d+(?:\.\d+)+)", value)
    if not match:
        _fail(f"Unrecognized version: {value!r}")
    return tuple(int(part) for part in match.group(1).split("."))


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"Could not read JSON input {path.name}: {exc}")
    if not isinstance(value, dict):
        _fail(f"JSON input {path.name} must contain an object")
    return value


def _check_mount(work: Path) -> dict[str, Any]:
    git_dir = work / ".git"
    if not work.is_dir() or not git_dir.is_dir() or git_dir.is_symlink():
        _fail("/work must be a mounted regular clone with a real .git directory")
    rlm_repo = Path(os.environ.get("RLM_REPO", ""))
    if not rlm_repo.is_absolute() or rlm_repo.resolve() != work.resolve():
        _fail("RLM_REPO must resolve to /work")

    head = _run(["git", "rev-parse", "HEAD"], cwd=work)
    return {"work_git_directory": True, "rlm_repo_is_work": True, "head": head}


def _check_private_auth_links(work: Path) -> dict[str, bool]:
    home = Path.home()
    state = (home / ".rlm-state").resolve()
    if not state.is_dir():
        _fail("private auth state volume is missing")
    checked: dict[str, bool] = {}
    for name in PRIVATE_AUTH_DIRS:
        link = home / name
        if not link.is_symlink():
            _fail(f"{name} must be a private state-volume symlink")
        target = link.resolve()
        try:
            target.relative_to(state)
        except ValueError:
            _fail(f"{name} does not resolve inside the private state volume")
        if not target.is_dir():
            _fail(f"{name} state target is not a directory")
        checked[name] = True
    return checked


def _materialize(work: Path, job: dict[str, Any], scenario_doc: dict[str, Any]):
    # The worker runs from an independent regular clone. Add its root before
    # importing the same helpers the host harness uses.
    sys.path.insert(0, str(work))
    from scripts.build_harness.harness.config import (  # noqa: PLC0415
        evaluate_when,
        load_cci,
        load_prepare_steps,
        prepare_scenario_project_root,
        select_scenarios,
    )
    from scripts.build_harness.harness.execution import verify_project_flags  # noqa: PLC0415

    selected = select_scenarios(scenario_doc.get("scenarios", []), [job["scenario_id"]])
    if len(selected) != 1:
        _fail("scenario input must select exactly one scenario")
    scenario = selected[0]
    if scenario.get("org_shape") != job.get("org_shape"):
        _fail("job org_shape does not match the selected scenario")
    base_cci = load_cci(work / "cumulusci.yml")
    scenario_dir = work / ".harness" / "parallel-probes" / job["run_id"] / job["scenario_id"]
    project_root = prepare_scenario_project_root(
        work,
        scenario_dir,
        base_cci,
        job.get("effective_flags", {}),
        org_shape=job["org_shape"],
    )
    if project_root.resolve() == work.resolve() or not project_root.is_dir():
        _fail("scenario workspace was not materialized separately")
    task_dir = project_root / "tasks"
    if not task_dir.is_dir() or task_dir.resolve() != (work / "tasks").resolve():
        _fail("materialized task paths do not resolve to the mounted clone")
    parsed_cci = load_cci(project_root / "cumulusci.yml")
    steps = load_prepare_steps(parsed_cci)
    if not steps:
        _fail("materialized prepare_rlm_org has no top-level steps")
    nested_guard_count = _count_nested_task_guards(parsed_cci, "prepare_rlm_org")
    if not nested_guard_count:
        _fail("selected prepare_rlm_org has no nested task conditions to verify")
    _check_task_modules(parsed_cci, "prepare_rlm_org", work)
    loaded = parsed_cci["project"]["custom"]
    guarded = {}
    for depth, step in _walk_flow(parsed_cci, "prepare_rlm_org"):
        if not depth:
            continue
        condition = step.get("when") or ""
        match = re.fullmatch(r"project_config\.project__custom__(\w+)", condition)
        if match and match[1] in job["effective_flags"]:
            key = match[1]
            selected = evaluate_when(condition, loaded, job.get("org_alias", "probe"))
            if selected != bool(job["effective_flags"][key]):
                _fail(f"Nested task condition mismatch for {key}")
            guarded[key] = selected
    if not guarded:
        _fail("No nested flag conditions could be verified")
    flags_error = verify_project_flags(project_root, job.get("effective_flags", {}))
    if flags_error:
        _fail(f"CCI did not load the materialized effective flags: {flags_error.message}")
    return project_root, {
        "task_paths_resolve_to_work": True,
        "task_modules_resolved": True,
        "top_level_steps": len(steps),
        "nested_flag_decisions": guarded,
        "nested_task_conditions": nested_guard_count,
        "cci_flags_verified": True,
    }


def _walk_flow(cci: dict[str, Any], flow_name: str, seen: set[str] | None = None, depth: int = 0):
    seen = set() if seen is None else seen
    if flow_name in seen:
        return
    seen.add(flow_name)
    flow = cci.get("flows", {}).get(flow_name, {})
    for step in (flow.get("steps") or {}).values():
        if not isinstance(step, dict):
            continue
        if "flow" in step:
            yield from _walk_flow(cci, str(step["flow"]), seen, depth + 1)
        elif "task" in step:
            yield depth, step


def _count_nested_task_guards(cci: dict[str, Any], flow_name: str) -> int:
    return sum(1 for depth, step in _walk_flow(cci, flow_name) if depth > 0 and step.get("when"))


def _check_task_modules(cci: dict[str, Any], flow_name: str, work: Path) -> None:
    tasks = cci.get("tasks", {})
    reachable = {str(step["task"]) for _depth, step in _walk_flow(cci, flow_name) if "task" in step}
    missing = []
    for task_name in reachable:
        definition = tasks.get(task_name, {})
        class_path = definition.get("class_path", "")
        module = class_path.rpartition(".")[0]
        if not module.startswith("tasks."):
            continue
        relative = Path(*module.split(".")).relative_to("tasks")
        candidates = [work / "tasks" / relative.with_suffix(".py"), work / "tasks" / relative / "__init__.py"]
        if not any(candidate.is_file() for candidate in candidates):
            missing.append(f"{task_name} ({class_path})")
    if missing:
        _fail("task modules are missing from the mounted clone: " + ", ".join(sorted(missing)))


def _versions() -> dict[str, str]:
    env = os.environ.copy()
    env.update({
        "SF_DISABLE_LOG_FILE": "true",
        "SF_DISABLE_TELEMETRY": "true",
        "SF_DISABLE_AUTOUPDATE": "true",
        "SF_USE_GENERIC_UNIX_KEYCHAIN": "true",
    })
    sf = _run(["sf", "--version"], timeout=30, env=env)
    cci = _run([_cci_python(), "-c", "import importlib.metadata as m; print(m.version('cumulusci'))"], timeout=20)
    py = sys.version.split()[0]
    node = _run(["node", "--version"], timeout=20)
    chromium = _run([os.environ.get("CHROME_BIN", "chromium"), "--version"], timeout=20)
    chromedriver = _run([os.environ.get("CHROMEDRIVER_PATH", "chromedriver"), "--version"], timeout=20)
    plugin_text = _run(["sf", "plugins"], timeout=45, env=env)
    match = re.search(r"(?im)^\s*sfdmu\s+(\d+(?:\.\d+)+)", plugin_text)
    if not match:
        _fail("SFDMU plugin version was not listed by sf plugins")
    sfdmu = match.group(1)
    if _version_tuple(sfdmu) < MIN_SFDMU:
        _fail(f"SFDMU {sfdmu} is below the required 5.6.4 floor")
    return {
        "python": py,
        "node": node,
        "sf": sf.splitlines()[0],
        "cumulusci": cci,
        "sfdmu": sfdmu,
        "chromium": chromium,
        "chromedriver": chromedriver,
    }


def _browser_worker(python: str, code: str, args: list[str], timeout: int = 90) -> dict[str, Any]:
    output = _run([python, "-c", code, *args], timeout=timeout)
    try:
        result = json.loads(output.splitlines()[-1])
    except (IndexError, json.JSONDecodeError) as exc:
        _fail(f"Browser smoke did not return JSON: {exc}")
    if not isinstance(result, dict) or not result.get("ok"):
        _fail(f"Browser smoke failed: {result!r}")
    return result


def _browser_smoke(temp_root: Path, run_id: str) -> dict[str, Any]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            marker = parse_qs(urlparse(self.path).query).get("marker", [""])[0]
            body = (
                "<script>if (localStorage.getItem('probe-marker') === null) "
                "localStorage.setItem('probe-marker', " + json.dumps(marker) + ");</script>ok"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    selenium_profile = temp_root / "selenium-profile"
    try:
        base = f"http://127.0.0.1:{server.server_port}/?marker="
        selenium_marker = f"{run_id}-selenium"
        playwright_marker = f"{run_id}-playwright"
        selenium_python = _cci_python()
        selenium_code = r'''import json, os, sys
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
opts = Options(); opts.add_argument('--headless=new'); opts.add_argument('--no-sandbox')
opts.add_argument('--disable-dev-shm-usage'); opts.add_argument('--user-data-dir=' + sys.argv[2])
if os.environ.get('CHROME_BIN'): opts.binary_location = os.environ['CHROME_BIN']
d = webdriver.Chrome(service=Service(os.environ.get('CHROMEDRIVER_PATH', '/usr/bin/chromedriver')), options=opts)
try:
 d.get(sys.argv[1] + sys.argv[3])
 value = d.execute_script("return localStorage.getItem('probe-marker')")
 print(json.dumps({'ok': value == sys.argv[3], 'marker': value, 'profile': d.capabilities.get('chrome', {}).get('userDataDir')}))
finally: d.quit()
'''
        selenium = _browser_worker(selenium_python, selenium_code, [base, str(selenium_profile), selenium_marker])
        if not selenium_profile.is_dir():
            _fail("Selenium did not create its isolated browser profile")
        ui_python = os.environ.get("RLM_SETUP_UI_PYTHON", "")
        if not ui_python or not Path(ui_python).is_file():
            _fail("RLM_SETUP_UI_PYTHON is missing or not executable")
        playwright_code = r'''import json, sys
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
 b = p.chromium.launch(headless=True)
 try:
  context = b.new_context()
  page = context.new_page(); page.goto(sys.argv[1] + sys.argv[2])
  value = page.evaluate("localStorage.getItem('probe-marker')")
  print(json.dumps({'ok': value == sys.argv[2], 'marker': value, 'context_isolated': True}))
 finally: b.close()
'''
        playwright = _browser_worker(ui_python, playwright_code, [base, playwright_marker])
        if selenium.get("marker") == playwright.get("marker"):
            _fail("Selenium and Playwright storage markers were not distinct")
        return {"selenium_profile_isolated": True, "selenium_storage_marker": selenium["marker"], "playwright_context_isolated": True, "playwright_storage_marker": playwright["marker"]}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _write_separation_markers(work: Path, run_id: str, project_root: Path) -> dict[str, bool]:
    robot = project_root / "robot/rlm-base/results"
    if not robot.is_symlink() or robot.resolve() != project_root.parent / "robot_results":
        _fail("Robot output is not linked to this scenario's results directory")
    plan = next((work / "datasets/sfdmu").rglob("export.json"), None)
    if not plan:
        _fail("No SFDMU data plan found")
    candidates = {
        "settings": work / "unpackaged" / "pre" / "2_settings",
        "sfdmu_reports": plan.parent / "reports",
        "robot_results": robot,
    }
    ux = work / "unpackaged" / "post_ux"
    for directory in (*candidates.values(), ux):
        if not directory.resolve().is_relative_to(work.resolve()):
            _fail("Output directory escapes the private clone")
    if not ux.is_dir() or not os.access(ux, os.W_OK):
        _fail("UX output directory is not available in the disposable clone")
    created_dirs: list[Path] = []
    for name, directory in candidates.items():
        if not directory.exists():
            directory.mkdir(parents=True)
            created_dirs.append(directory)
        if not directory.is_dir() or not os.access(directory, os.W_OK):
            _fail(f"{name} output directory is not available in the disposable clone")
    all_dirs = [path.resolve() for path in candidates.values()] + [ux.resolve()]
    if len(set(all_dirs)) != len(all_dirs):
        _fail("settings, UX, SFDMU reports, and Robot output paths are not separate")
    markers = [directory / f".parallel-probe-{run_id}.txt" for directory in candidates.values()]
    if any(list(directory.glob(".parallel-probe-*")) for directory in candidates.values()):
        _fail("a per-run output marker already exists; refusing to overwrite it")
    owned = []
    try:
        for path in markers:
            with path.open("x", encoding="utf-8") as handle:
                owned.append(path)
                handle.write(f"{run_id}:{path.parent.name}\n")
        for path in markers:
            try:
                path.resolve().relative_to(work.resolve())
            except ValueError:
                _fail("parallel output marker escaped the private clone")
            if path.read_text(encoding="utf-8").strip() != f"{run_id}:{path.parent.name}":
                _fail("parallel output marker read-back failed")
    finally:
        for path in owned:
            path.unlink(missing_ok=True)
        for directory in reversed(created_dirs):
            try:
                directory.rmdir()
            except OSError:
                pass
    return {
        "settings_marker_roundtrip": True,
        "sfdmu_reports_marker_roundtrip": True,
        "robot_results_marker_roundtrip": True,
        "ux_directory_private_and_writable": True,
        "output_paths_distinct": True,
        "markers_inside_work": True,
        "markers_cleaned": True,
    }


def _assemble_ux(work: Path, project_root: Path, flags: dict) -> int:
    # Exercise the task's own template generator without invoking deploy or
    # creating a Salesforce connection. All writes stay in disposable /work.
    from tasks import rlm_ux_assembly as ux

    if Path(ux.__file__).resolve() != work / "tasks/rlm_ux_assembly.py":
        _fail("UX task was imported from outside the selected clone")
    output = project_root / "unpackaged/post_ux"
    if output.resolve() != work / "unpackaged/post_ux":
        _fail("UX output does not resolve to the worker's clone")
    context = ux.UxContext(repo_root=project_root, features=ux.features_from_custom(flags))
    manifest = ux.UxAssembler(context).run(output, metadata_type="applications")
    saved = _load_json(output / "assembly_manifest.json")
    if not manifest["assembled"] or saved["assembled"] != manifest["assembled"]:
        _fail("UX assembly output did not match its manifest")
    return len(manifest["assembled"])


def run_probe(job_path: Path, scenario_path: Path, *, work: Path = Path("/work")) -> dict[str, Any]:
    started_at = time.time()
    job = _load_json(job_path)
    scenario_doc = _load_json(scenario_path)
    for key in ("run_id", "source", "effective_flags", "scenario_id", "org_shape", "org_alias", "dev_hub"):
        if key not in job:
            _fail(f"job input is missing {key}")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", str(job["run_id"])):
        _fail("run_id is not a safe path segment")
    work = work.resolve()
    mount = _check_mount(work)
    if job["source"].get("commit") != mount["head"]:
        _fail("mounted clone HEAD does not match the job source.commit")
    auth = _check_private_auth_links(work)
    project_root, config_proof = _materialize(work, job, scenario_doc)
    config_proof["ux_applications_assembled"] = _assemble_ux(work, project_root, job["effective_flags"])
    versions = _versions()
    with tempfile.TemporaryDirectory(prefix="parallel-probe-") as temp:
        browser_proof = _browser_smoke(Path(temp), str(job["run_id"]))
    output_proof = _write_separation_markers(work, str(job["run_id"]), project_root)
    return {
        "run_id": job["run_id"],
        "status": "passed",
        "started_at": started_at,
        "finished_at": time.time(),
        "versions": versions,
        "proof": {
            "mounted_clone": mount,
            "private_auth_links": auth,
            "scenario_workspace": str(project_root.relative_to(work)),
            "configuration": config_proof,
            "browsers": browser_proof,
            "output_separation": output_proof,
            "no_org_operations": True,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_json", type=Path)
    parser.add_argument("scenario_json", type=Path)
    args = parser.parse_args(argv)
    try:
        result = run_probe(args.job_json, args.scenario_json)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, sort_keys=True))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
