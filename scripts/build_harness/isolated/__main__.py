"""Host interface for isolated scratch builds."""

from __future__ import annotations

import argparse
import json
import shlex
import signal
import sys
import time
from pathlib import Path

import yaml

from scripts.build_harness.harness.config import ROOT

from . import verification
from .source import DEFAULT_EXCLUDES
from .spec import prepare_job
from .statuses import RECOVERY, TERMINAL, VISIBLE
from .fsutil import jobs_root
from .live_docker import MAX_WORKERS


def _stop_options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--stop-after-step", type=int)
    group.add_argument("--no-stop-after-step", action="store_true")


def _verification_options(parser):
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--verify-profile", metavar="NAME",
                        help="Enable a named profile (see verification-profiles)")
    choice.add_argument("--verify-check", action="append", metavar="ID",
                        help="Enable just this check, repeat to combine checks")


def _selection(args):
    if getattr(args, "verify", False) or args.verify_profile is not None or args.verify_check:
        return verification.resolve(args.verify_profile, args.verify_check)
    return None


def parse_flags(values: list[str]) -> dict:
    result = {}
    for item in values:
        key, sep, raw = item.partition("=")
        if not key or not sep or not raw or key in result:
            raise FlagError("Use one --flag NAME=VALUE per setting, without duplicates")
        try:
            result[key] = json.loads(raw)
        except json.JSONDecodeError:
            result[key] = raw
    return result


class FlagError(ValueError):
    """A malformed flag assignment."""


class CliUsageError(ValueError):
    pass


class CliArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise CliUsageError(message)


def _emit(args, result, code=0, error_type=None, message=None, *, job_key=None, next_command=None, capacity=None):
    if getattr(args, "format", "legacy") == "json":
        if code:
            error = {"code": code, "type": error_type or "failed", "message": message or "Operation failed."}
            if result is not None:
                error["results"] = result
            if capacity is not None:
                error["capacity"] = capacity
            if job_key:
                error["job_key"] = job_key
            if next_command:
                error["next_command"] = next_command
            payload = {"ok": False, "error": error}
        else:
            payload = {"ok": True, "result": result}
        print(json.dumps(payload, indent=2))
    else:
        if result is not None:
            print(json.dumps(result, indent=2))
        if code and message:
            print(message, file=sys.stderr)
    return code


def _result_code(command, result):
    statuses = [row.get("status") for row in result if isinstance(row, dict)] if isinstance(result, list) else []
    if any(status in RECOVERY
           for status in statuses):
        return 50, "recovery_needed", "Worker recovery or cleanup is required."
    if any(status == "resume_blocked" for status in statuses):
        return 30, "resume_blocked", "Resume is blocked by the current job state."
    if "paused" in statuses and all(status in {"passed", "paused"} for status in statuses):
        return 4, "paused", "The build paused at a resumable checkpoint."
    if command == "cleanup":
        success = all(row.get("disposed_at") for row in result)
    elif command in {"check", "run", "recover", "resume"}:
        success = all(status in {"ready", "passed", "submitted", "running", "queued", "starting"}
                      for status in statuses) and len(statuses) == len(result)
    else:
        success = True
    if success:
        return 0, None, None
    return 10, "failed", "The operation failed."


def _error_code(command, exc):
    from .live import HubCapacityError, ResumeBlockedError
    from .launcher import SubmissionError

    if isinstance(exc, SubmissionError):
        return 10, "submission_failed", str(exc)

    if isinstance(exc, HubCapacityError):
        message = "Dev Hub scratch capacity is unavailable."
        if exc.capacity:
            if "daily" in exc.capacity["limiting"]:
                message += " Wait for daily signups to replenish. Deleting orgs will not restore them."
            else:
                message += " Wait for active slots to become available."
        return 40, "hub_full", message
    if isinstance(exc, ResumeBlockedError):
        return 30, "resume_blocked", "Resume is blocked by the current job state."
    if isinstance(exc, FlagError):
        return 20, "validation", str(exc)
    if isinstance(exc, CliUsageError):
        return 20, "validation", "Invalid command arguments. See the command's --help."
    if isinstance(exc, FileNotFoundError):
        return 20, "validation", "A required file or executable is missing."
    if isinstance(exc, PermissionError):
        return 20, "validation", "A required file or executable is inaccessible."
    if isinstance(exc, (json.JSONDecodeError, yaml.YAMLError)):
        return 20, "validation", "A configuration or receipt could not be parsed."
    if isinstance(exc, (ValueError, OSError, KeyError, TypeError)):
        return 20, "validation", "The request or job state is invalid."
    return 10, "failed", "The operation failed."


def _wait_for_status(rows, target):
    return bool(rows) and all(row.get("status") in TERMINAL if target == "terminal"
                              else row.get("status") == target for row in rows)


def _status_table(rows):
    headers = ("JOB", "ALIAS", "STATUS", "UPDATED", "EXPIRY", "NEXT ACTION")
    values = []
    for row in rows:
        updated = row.get("updated")
        if isinstance(updated, (int, float)):
            updated = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(updated))
        values.append((str(row.get("run_id", "")), str(row.get("host_alias", "")), str(row.get("status", "unknown")),
                       str(updated or ""), str(row.get("expiration") or ""),
                       str(row.get("next_action") or "")))
    widths = [max(len(headers[i]), *(len(row[i]) for row in values)) if values else len(headers[i])
              for i in range(len(headers))]
    line = "  ".join(headers[i].ljust(widths[i]) for i in range(len(headers)))
    separator = "  ".join("-" * width for width in widths)
    body = ["  ".join(value.ljust(widths[i]) for i, value in enumerate(row)) for row in values]
    return "\n".join([line, separator, *(body or ["(no jobs found)"])])


def _next_command(command, code, args, *, affected=None):
    jobs = getattr(args, "job", [])
    if isinstance(jobs, Path):
        jobs = [jobs]
    job = shlex.quote(str(jobs[0])) if jobs else None
    context = getattr(args, "context", None)
    if not job:
        return None
    if code == 40 and context and getattr(args, "image", None):
        return shlex.join(["python", "-m", "scripts.build_harness.isolated", "check",
                           *map(str, jobs), "--context", context, "--image", args.image,
                           "--workers", str(args.workers), "--format", "json"])
    if context:
        context = shlex.quote(context)
    if code == 50 and context and not (affected or {}).get("unresolved_signup"):
        return f"python -m scripts.build_harness.isolated recover {job} --context {context}"
    if code == 4 and context:
        return f"python -m scripts.build_harness.isolated resume {job} --context {context}"
    return f"python -m scripts.build_harness.isolated status {job}"


def _build_parser():
    parser = CliArgumentParser(
        prog="python -m scripts.build_harness.isolated",
        description="Prepare, check and manage isolated scratch builds.",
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
    prepare.add_argument("--jobs-dir", type=Path, default=jobs_root())
    prepare.add_argument("--scenario", required=True, help="Profile from the captured scenarios.json")
    prepare.add_argument("--host-alias", help="Exact host Salesforce CLI alias (default: generated per job)")
    prepare.add_argument("--dev-hub", required=True, help="Intended hub alias or username (recorded only)")
    prepare.add_argument("--shape", help="Use another scratch shape with the profile’s settings")
    prepare.add_argument("--days", type=int, default=7)
    _stop_options(prepare)
    prepare.add_argument("--flag", action="append", default=[], metavar="NAME=VALUE",
                         help="Override a project.custom value, e.g. analytics=false. Repeat as needed.")
    doctor = commands.add_parser("doctor", help="Read-only preflight of Salesforce, Dev Hub and Docker")
    doctor.add_argument("--context", default="", help="Local Docker context")
    doctor.add_argument("--image", default="", help="Local RLM worker name:tag, digest or image ID")
    doctor.add_argument("--dev-hub", required=True, help="Connected Dev Hub alias or username")

    for name, help_text in (
        ("check", "Check live Hub support, limits and Docker capacity without creating orgs"),
        ("run", "Create scratch orgs on the host and build in Docker"),
        ("recover", "Reattach to a worker or retry verification and cleanup"),
        ("resume", "Resume a failed harness checkpoint on its original worker"),
        ("cleanup", "Release a stopped worker after verifying retained host access"),
    ):
        live = commands.add_parser(name, help=help_text)
        live.add_argument("job", type=Path, nargs="+")
        live.add_argument("--context", required=True, help="Local Docker context")
        live.add_argument("--workers", type=int, choices=range(1, MAX_WORKERS + 1), default=2)
        live.add_argument("--timeout", type=int, default=10800,
                          help="Detach after this many seconds per harness invocation")
        if name in {"check", "run", "resume"}:
            _stop_options(live)
        if name in {"run", "resume", "recover"}:
            live.add_argument("--detach", action="store_true", help="Return after submitting the host coordinator")
        if name == "recover":
            live.add_argument("--continue-signup", metavar="ORG_ID",
                              help="Start the original build after verifying this exact 18-character scratch org ID")
        if name in {"check", "run"}:
            live.add_argument("--signup-workers", type=int, choices=range(1, 5), default=4,
                              help="Maximum concurrent isolated scratch signups within this batch (also bounded by --workers)")
            live.add_argument("--image", required=True)
            live.add_argument("--allow-unverified-instance", action="store_true",
                              help="Try a pinned instance without Hub history after checking field support")
            live.add_argument("--verify", action="store_true",
                              help="Check features against effective flags (default profile: enhanced)")
            _verification_options(live)
        if name == "run":
            live.add_argument("--allow-create", action="store_true", required=True,
                              help="Authorize host scratch creation. Each worker receives only its own scratch login")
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
    status.add_argument("--wait-for", choices=["terminal", *sorted(VISIBLE)])
    status.add_argument("--timeout", type=int, choices=range(1, 3601), metavar="SECONDS", default=300,
                        help="Maximum seconds to wait for --wait-for (1-3600)")
    cancel = commands.add_parser("cancel", help="Cancel one job that has not started worker creation")
    cancel.add_argument("job", type=Path)
    cancel.add_argument("--context", required=True, help="Docker context recorded for the job")
    prune = commands.add_parser("prune", allow_abbrev=False,
                                help="Preview local job artifacts. Deletion requires --apply")
    prune.add_argument("--verification", action="store_true",
                       help="Prune only completed stand-alone verify-org receipts, minimum age 30 days")
    prune.add_argument("--job", action="append", type=Path, metavar="JOB",
                       help="Limit to an exact job directory or path from eligible. Repeat for more jobs.")
    prune.add_argument("--older-than-days", type=int, metavar="DAYS",
                       help="Minimum age in days (default 30, or 0 with --force)")
    prune.add_argument("--force", action="store_true",
                       help="Include inactive jobs of any age, even paused and unresolved jobs. Requires confirmation to delete.")
    prune.add_argument("--confirm", metavar="TOKEN",
                       help="Confirm the exact --force preview for non-interactive --apply")
    prune.add_argument("--apply", action="store_true", help="Delete only eligible job artifacts")
    verify = commands.add_parser("verify", help="Validate completed build receipts and current host access")
    verify.add_argument("job", type=Path, nargs="+")
    profiles = commands.add_parser("verification-profiles", help="List verification profiles and check IDs")
    existing = commands.add_parser("verify-org", help="Run read-only feature checks on an existing org")
    existing.add_argument("--target-org", required=True, help="Salesforce CLI alias or username")
    existing.add_argument("--flags", required=True, type=Path, help="Effective flags YAML or scenario manifest JSON")
    _verification_options(existing)
    delete = commands.add_parser("delete-org", help="Preview retiring one released scratch org")
    delete.add_argument("job", type=Path)
    delete.add_argument("--confirm-alias", help="Permanently delete only the matching scratch org")
    for name, command in commands.choices.items():
        if name not in {"logs", "watch"}:
            formats = ("legacy", "json", "table") if name == "status" else ("legacy", "json")
            command.add_argument("--format", choices=formats, default="legacy",
                                 help="Use json for a stable machine-readable envelope")
    return parser


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    parser = _build_parser()
    args = None
    try:
        args = parser.parse_args(argv)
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
            result["runner_digest"] = job.get("runner_digest")
        elif args.command == "verification-profiles":
            result = dict(default=verification.DEFAULT, profiles=verification.profiles(),
                          checks={key: dict(label=check.label, flags=check.flags)
                                  for key, check in verification.CHECKS.items()})
        elif args.command == "verify-org":
            from .features import verify_org
            from .live import host_sf
            result = verify_org(host_sf(), args.target_org, args.flags,
                                verification.resolve(args.verify_profile, args.verify_check))
            if result["status"] != "passed":
                return _emit(args, result, 10, "failed", "Inspect the feature receipt for the failed check.")
        elif args.command == "verify":
            from .completed import ReceiptError, verify as verify_job
            from .live_auth import SalesforceError
            result = []
            for path in args.job:
                try:
                    result.append(verify_job(path))
                except ReceiptError as exc:
                    result.append(dict(run_id=path.name, status="failed", reason=str(exc)))
                except SalesforceError:
                    result.append(dict(run_id=path.name, status="failed", reason="Host identity check failed."))
                except (ValueError, KeyError, TypeError, OSError, RuntimeError):
                    result.append(dict(run_id=path.name, status="failed", reason="Unreadable or invalid build evidence."))
            failed = next((row for row in result if row["status"] != "passed"), None)
            if failed:
                return _emit(args, result, 10, "failed", "Check build receipts and host access.",
                             job_key=failed["run_id"])
        elif args.command == "delete-org":
            from .completed import delete_org
            result = delete_org(args.job, args.confirm_alias)
        elif args.command == "doctor":
            from .launcher import doctor
            result = doctor(args.context, args.image, args.dev_hub)
        elif args.command == "prune":
            from .prune_jobs import prune_jobs
            options = dict(older_than_days=args.older_than_days, force=args.force, jobs=args.job)
            if args.verification:
                options["verification"] = True
            if args.force and args.apply and args.confirm is None:
                preview = prune_jobs(**options)
                if args.format == "json" or not sys.stdin.isatty():
                    return _emit(args, preview, 20, "confirmation_required",
                                 "Review the forced preview and supply --confirm with its confirmation token.")
                print(json.dumps(preview, indent=2), file=sys.stderr)
                print("Type the confirmation token to permanently discard these jobs: ", end="", file=sys.stderr, flush=True)
                args.confirm = sys.stdin.readline().strip()
            result = prune_jobs(**options, apply=args.apply, confirm=args.confirm)
            if args.apply and result["eligible"] != result["removed"]:
                return _emit(args, result, 10, "cleanup_failed", "Some selected artifacts could not be removed.")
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
            deadline = time.monotonic() + args.timeout
            while True:
                result = statuses(args.job, args.jobs_dir)
                if not args.wait_for or _wait_for_status(result, args.wait_for):
                    break
                if time.monotonic() >= deadline:
                    if args.format == "table":
                        print(_status_table(result))
                        return 10
                    return _emit(args, result, 10, "failed", "Timed out waiting for the requested job status.")
                time.sleep(min(1, max(0, deadline - time.monotonic())))
            if args.format == "table":
                print(_status_table(result))
                return 0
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
                           stop_after_step=getattr(args, "stop_after_step", None),
                           no_stop_after_step=getattr(args, "no_stop_after_step", False))
            if hasattr(args, "signup_workers"):
                options.update(signup_workers=args.signup_workers, verification=_selection(args))
            if getattr(args, "continue_signup", None) is not None:
                options.update(continue_signup=args.continue_signup)
            if getattr(args, "detach", False):
                from .launcher import submit
                result = submit(args.job, **options)
            else:
                result = coordinate(args.job, **options)
            code, error_type, message = _result_code(args.command, result)
            # Report the affected sibling rather than blindly resuming the first job.
            affected = next((row for row in result if _result_code(args.command, [row])[0] == code), None)
            if affected and code:
                matches = [path for path in args.job if path.name == affected.get("run_id")]
                args.job = matches or [args.job[result.index(affected)]]
            return _emit(args, result, code, error_type, message,
                         job_key=(affected or {}).get("run_id"),
                         next_command=_next_command(args.command, code, args, affected=affected) if code else None)
        else:
            result = None
        return _emit(args, result)
    except Exception as exc:
        code, error_type, message = _error_code(getattr(args, "command", "cli"), exc)
        requested_json = getattr(args, "format", None) == "json" or (
            isinstance(argv, (list, tuple)) and any(
                argv[index:index + 2] == ["--format", "json"] or argv[index] == "--format=json"
                for index in range(len(argv))
            )
        )
        if requested_json:
            job_paths = getattr(args, "job", []) if args is not None else []
            from .live import HubCapacityError
            if isinstance(job_paths, Path):
                job_paths = [job_paths]
            job_key = job_paths[0].name if job_paths else None
            capacity = None
            if isinstance(exc, HubCapacityError):
                capacity = exc.capacity
                job_key = exc.job_key or job_key
            return _emit(argparse.Namespace(format="json"), None, code, error_type, message,
                         job_key=job_key, capacity=capacity, next_command=_next_command(getattr(args, "command", "cli"), code, args)
                         if args is not None else None)
        print(f"{getattr(args, 'command', 'cli')} failed: {exc}", file=sys.stderr)
        return code


def _terminate(signum, frame):
    # Unwind the executor so each bounded worker can run its cleanup before exit.
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _terminate)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
