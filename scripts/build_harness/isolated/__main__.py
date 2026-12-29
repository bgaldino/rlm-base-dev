"""Host interface for isolated scratch builds and credential-free Docker probes."""

from __future__ import annotations

import argparse
import fcntl
import json
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

import yaml

from scripts.build_harness.harness.config import ROOT

from .auth import FAULTS, MODES, rehearse
from .source import DEFAULT_EXCLUDES
from .spec import prepare_job, validate_job


def parse_flags(values: list[str]) -> dict:
    result = {}
    for item in values:
        key, sep, raw = item.partition("=")
        if not key or not sep or not raw or key in result:
            raise ValueError("Use one --flag NAME=VALUE per setting, without duplicates")
        try:
            result[key] = json.loads(raw)
        except json.JSONDecodeError:
            result[key] = raw
    return result


def smoke(directories: list[Path], image: str) -> list[dict]:
    from .worker import run_worker

    if not 1 <= len(directories) <= 2:
        raise ValueError("Pass one job for a baseline or two jobs for an isolation test")
    jobs = [d.resolve(strict=True) for d in directories]
    with ExitStack() as stack:
        aliases = set()
        for directory in jobs:
            # Lock the existing file without creating anything in an unvalidated path.
            lock = stack.enter_context((directory / "job.json").open("rb"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError(f"Job is already in use: {directory.name}") from exc
            manifest = validate_job(directory)
            alias = manifest["sf_alias"].casefold()
            if alias in aliases:
                raise ValueError("Two jobs resolve to the same Salesforce CLI alias")
            aliases.add(alias)

        # Validate both inputs before starting either worker. A failed probe
        # must not release the other job's lock until its worker has exited.
        with ThreadPoolExecutor(max_workers=len(jobs)) as executor:
            probes = [executor.submit(run_worker, d, image) for d in jobs]
            results = [probe.result() for probe in probes]
        for directory in jobs:
            validate_job(directory)
        return results


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.build_harness.isolated",
        description="Prepare jobs, run offline checks or coordinate live scratch builds.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="Capture one local revision and its settings")
    prepare.add_argument("--source", type=Path, default=ROOT, help="Root of a clone or linked worktree")
    prepare.add_argument("--ref", help="Local branch, tag or commit (defaults to HEAD)")
    prepare.add_argument("--include-local", action="store_true", help="Include current worktree edits")
    capture = prepare.add_mutually_exclusive_group()
    capture.add_argument("--exclude-file", type=Path, default=DEFAULT_EXCLUDES,
                         help="Replace the default list of omitted directories")
    capture.add_argument("--full-source", action="store_const", const=None, dest="exclude_file",
                         help="Include all tracked directories, keeping privacy checks")
    prepare.add_argument("--jobs-dir", type=Path, default=Path.home() / ".rlm-builds" / "runs")
    prepare.add_argument("--scenario", required=True, help="Profile from the captured scenarios.json")
    prepare.add_argument("--host-alias", help="Exact host Salesforce CLI alias (default: generated per job)")
    prepare.add_argument("--dev-hub", required=True, help="Intended hub alias or username (recorded only)")
    prepare.add_argument("--shape", help="Use another scratch shape with the profile’s settings")
    prepare.add_argument("--days", type=int, default=7)
    stop_choice = prepare.add_mutually_exclusive_group()
    stop_choice.add_argument("--stop-after-step", type=int)
    stop_choice.add_argument("--no-stop-after-step", action="store_true")
    prepare.add_argument("--flag", action="append", default=[], metavar="NAME=VALUE",
                         help="Override a project.custom value, e.g. analytics=false. Repeat as needed.")
    probe = commands.add_parser("smoke", help="Run one or two offline Docker workers")
    probe.add_argument("job", type=Path, nargs="+", help="Prepared job directory")
    probe.add_argument("--image", required=True, help="Already installed RLM image tag or digest")
    auth = commands.add_parser("auth-smoke", help="Rehearse credential handoff using synthetic CLI registries only")
    auth.add_argument("job", type=Path, help="Prepared job directory")
    auth.add_argument("--path", choices=(*MODES, "both"), default="both", help="Simulated creation location")
    auth.add_argument("--fault", choices=FAULTS, default="none", help="Inject a simulated failure")
    for name, help_text in (
        ("check", "Check live Hub support, limits and Docker capacity without creating orgs"),
        ("run", "Create fresh scratch orgs in Docker and run the full harness"),
        ("recover", "Reattach to an existing worker or retry handoff and cleanup"),
        ("resume", "Resume a failed harness checkpoint on its original worker"),
        ("cleanup", "Release a stopped worker after verifying retained host access"),
    ):
        live = commands.add_parser(name, help=help_text)
        live.add_argument("job", type=Path, nargs="+")
        live.add_argument("--context", required=True, help="Local Docker context")
        live.add_argument("--workers", type=int, choices=range(1, 5), default=2)
        live.add_argument("--timeout", type=int, default=10800,
                          help="Detach after this many seconds per harness invocation")
        if name in {"check", "run", "resume"}:
            stop_choice = live.add_mutually_exclusive_group()
            stop_choice.add_argument("--stop-after-step", type=int)
            stop_choice.add_argument("--no-stop-after-step", action="store_true")
        if name in {"run", "resume", "recover"}:
            live.add_argument("--detach", action="store_true", help="Return after submitting the host coordinator")
        if name in {"check", "run"}:
            live.add_argument("--image", required=True)
            live.add_argument("--allow-unverified-instance", action="store_true",
                              help="Try a pinned instance without Hub history after checking field support")
        if name == "run":
            live.add_argument("--verify-features", action="store_true",
                              help="Stage and verify RLM feature expectations from the effective flags")
            live.add_argument("--allow-create", action="store_true", required=True,
                              help="Authorize creation and sharing the selected hub with trusted workers")
    logs = commands.add_parser("logs", help="Replay safe task and step events in time order")
    logs.add_argument("job", type=Path, nargs="+")
    logs.add_argument("--follow", action="store_true")
    watch = commands.add_parser("watch", help="Read local progress without credentials or Docker")
    watch.add_argument("job", type=Path, nargs="+")
    watch.add_argument("--follow", action="store_true")
    watch.add_argument("--steps", action="store_true")
    stop = commands.add_parser("stop", help="Request a cooperative stop at a top-level step boundary")
    stop.add_argument("job", type=Path, nargs="+")
    stop.add_argument("--context", required=True, help="Docker context recorded for the active job")
    stop_choice = stop.add_mutually_exclusive_group()
    stop_choice.add_argument("--after-step", nargs="?", const="current", default="current")
    stop_choice.add_argument("--clear", action="store_true")
    timeline = commands.add_parser("timeline", help="Compare task decisions and outcomes from local job artifacts")
    timeline.add_argument("job", type=Path, nargs="+")
    timeline.add_argument("--step", type=int, help="Top-level step number")
    timeline.add_argument("--attempt", type=int, help="Attempt number")
    timeline.add_argument("--task", help="Exact task name")
    status = commands.add_parser("status", help="Read safe status for prepared isolated jobs")
    status.add_argument("job", type=Path, nargs="*")
    status.add_argument("--jobs-dir", type=Path)
    cancel = commands.add_parser("cancel", help="Cancel one job that has not started worker creation")
    cancel.add_argument("job", type=Path)
    cancel.add_argument("--context", required=True, help="Docker context recorded for the job")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            directory = prepare_job(
                args.source, args.jobs_dir, ref=args.ref, include_local=args.include_local,
                scenario_id=args.scenario, dev_hub=args.dev_hub, days=args.days, host_alias=args.host_alias,
                overrides=parse_flags(args.flag), shape=args.shape, exclude_file=args.exclude_file,
                stop_after_step=args.stop_after_step, no_stop_after_step=args.no_stop_after_step,
            )
            job = json.loads((directory / "job.json").read_text(encoding="utf-8"))
            result = {key: job[key] for key in (
                "run_id", "source", "scenario_id", "org_shape", "org_alias", "sf_alias",
                "dev_hub", "days", "flag_report",
            )}
            result["job_dir"] = str(directory)
        elif args.command == "logs":
            from .telemetry import logs
            logs(args.job, args.follow)
            return 0
        elif args.command == "watch":
            from .telemetry import watch
            watch(args.job, args.follow, args.steps)
            return 0
        elif args.command == "timeline":
            from .launcher import timeline
            filters = {k: getattr(args, k) for k in ("step", "attempt", "task") if getattr(args, k) is not None}
            result = []
            for path in args.job:
                tasks = timeline(path)
                result.append(dict(run_id=path.absolute().name, has_evidence=bool(tasks),
                                   tasks=[row for row in tasks if all(row[k] == v for k, v in filters.items())]))
        elif args.command == "status":
            from .launcher import statuses
            result = statuses(args.job, args.jobs_dir)
        elif args.command == "cancel":
            from .launcher import cancel
            result = cancel(args.job, context=args.context)
        elif args.command == "stop":
            from .stop import request_stop
            values = []
            for directory in args.job:
                raw = args.after_step
                after_step = int(raw) if raw.isdecimal() else raw
                values.append(request_stop(directory, after_step=after_step, clear=args.clear,
                                           context=args.context))
            result = values
        elif args.command in {"check", "run", "recover", "resume", "cleanup"}:
            from .live import coordinate
            options = dict(action=args.command, context=args.context, image=getattr(args, "image", None),
                           workers=args.workers, timeout=args.timeout,
                           allow_unverified=getattr(args, "allow_unverified_instance", False),
                           verify_rlm=getattr(args, "verify_features", False),
                           stop_after_step=getattr(args, "stop_after_step", None),
                           no_stop_after_step=getattr(args, "no_stop_after_step", False))
            if getattr(args, "detach", False):
                from .launcher import submit
                result = submit(args.job, **options)
            else:
                result = coordinate(args.job, **options)
            print(json.dumps(result, indent=2))
            if any(r.get("status") == "paused" for r in result):
                return 4
            if getattr(args, "detach", False) and all(r.get("status") == "submitted" for r in result):
                return 0
            return 0 if all(r["status"] in {"ready", "passed"} or
                            (args.command == "cleanup" and r.get("disposed_at")) for r in result) else 1
        elif args.command == "auth-smoke":
            result = rehearse(args.job, args.path, args.fault)
            print(json.dumps(result, indent=2))
            return 0 if result["status"] == "passed" else 1
        else:
            result = smoke(args.job, args.image)
        print(json.dumps(result, indent=2))
        return 0
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        print(f"{args.command} failed: {exc}", file=sys.stderr)
        return 1


def _terminate(signum, frame):
    # Unwind the executor so each bounded worker can run its cleanup before exit.
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _terminate)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
