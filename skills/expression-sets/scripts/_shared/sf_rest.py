# GENERATED COPY of scripts/sf_rest.py. Do not edit: change the source and run scripts/ai/sync_skill_copies.py.
"""One REST call to a Salesforce org through the `sf` CLI, for scripts and toolkits (stdlib only).

Import it by its plain name, with ``scripts/`` on ``sys.path`` (``scripts/ai/check_helper_imports.py`` says why).
`sf` holds the credentials: no token passes through here.

A script needs `Transport` and `SfRestError`. The clients of the expression set and the decision table toolkits
build on `request`, `run_sf` and `records`, each with an error class of its own.

The two toolkits differ in three ways, which are arguments here. The defaults are the expression set toolkit's:
`terse=True` gives the decision table toolkit's shorter error texts, `log_file=True` leaves `sf`'s own log file on.
`shape` says what a dry run prints of a body; each toolkit counts other parts of a large one.
"""
import json
import os
import subprocess
import sys
from urllib.parse import quote

API_VERSION = "68.0"
READ_TIMEOUT = 120  # seconds
WRITE_TIMEOUT = 600  # a write that activates or rebuilds something can take minutes on the server
READS = ("GET", "HEAD")
_AUTH_CODES = {"INVALID_SESSION_ID", "INVALID_AUTH_HEADER"}


class SfRestError(RuntimeError):
    """A call that failed, with the platform's `error_codes`, the raw `body` and `sf`'s `returncode`."""

    def __init__(self, message, *, error_codes=None, body="", returncode=None):
        super().__init__(message)
        self.error_codes, self.body, self.returncode = error_codes or [], body, returncode

    def has_error_code(self, code):
        return code in self.error_codes


def eprint(*args, **kwargs):
    print(*args, file=sys.stderr, **kwargs)


def error_codes(text):
    """The `errorCode` values of a REST error body, or []."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return []
    rows = data if isinstance(data, list) else [data]
    return [r["errorCode"] for r in rows if isinstance(r, dict) and r.get("errorCode")]


def run_sf(args, *, input_text=None, timeout=READ_TIMEOUT, error=SfRestError, terse=False, log_file=False):
    """Run `sf` and return the finished process, whatever its exit code."""
    env = dict(os.environ)
    if not log_file:  # `sf` dies with EPERM where its log folder is read-only (an agent sandbox)
        env.setdefault("SF_DISABLE_LOG_FILE", "true")
    try:
        return subprocess.run(["sf", *args], capture_output=True, text=True, input=input_text, timeout=timeout, env=env)
    except FileNotFoundError as exc:
        org = args[args.index("--target-org") + 1] if "--target-org" in args[:-1] else None
        login = ("`sf org login web --alias <alias>`" if terse else f"`sf org login web --alias {org}`" if org
                 else "`sf org login web` with the alias you pass as --target-org")
        raise error(f"The 'sf' CLI was not found on PATH. Install the Salesforce CLI and authenticate to your org ({login}).") from exc
    except subprocess.TimeoutExpired as exc:
        raise error(f"'sf {' '.join(args)}' timed out after {timeout}s.") from exc


def failure_text(method, path, target_org, codes, detail, terse):
    if terse and codes:
        return detail
    note = f" [{', '.join(codes)}]" if codes else ""
    text = f"sf api request {method} '{path}' failed for org '{target_org}'{note}:\n{detail}"
    if not codes or _AUTH_CODES.intersection(codes):
        alias = "alias or username" if terse else "alias, e.g. 'rlm-base__beta'"
        text += (f"\n\nConfirm the SF CLI alias is correct (this is the *sf* {alias}, not the CCI alias) and that you are "
                 f"authenticated (`sf org login web --alias {target_org}`).")
    return text


def body_shape(body, details=None):
    """One line for a dry run: a small body as it is, a large one by its size, keys and `details(body)`."""
    if body is None:
        return ""
    raw = json.dumps(body)
    if len(raw) <= 200:
        return raw
    if isinstance(body, dict):
        return f"<{len(raw)} bytes> " + "; ".join([f"keys={sorted(body)}", *(details(body) if details else [])])
    return f"<{len(raw)} bytes, list of {len(body)}>" if isinstance(body, list) else f"<{len(raw)} bytes>"


def request(method, path, body=None, *, target_org, api_version=API_VERSION, dry_run=False, logger=None, timeout=None,
            run=None, shape=body_shape, error=SfRestError, terse=False, log_file=False):
    """The parsed answer of one call ({} for an empty one). `path` is relative to `/services/data/vXX.0/`.

    With `dry_run` a write is logged and skipped; a read always runs. `run` replaces `run_sf`.
    """
    method = method.upper()
    full = f"/services/data/v{api_version}/{path.lstrip('/')}"
    if dry_run and method not in READS:
        (logger or eprint)(f"[dry-run] {method} {full} {shape(body)}")
        return {}
    args = ["api", "request", "rest", full, "-X", method, "--target-org", target_org]
    text = json.dumps(body) if body is not None else None
    if text is None and method not in READS:
        text = ""  # `sf` refuses a write without a body, such as DELETE; an empty one satisfies it
    if text is not None:
        args += ["-b", "-"]
    timeout = timeout if timeout is not None else READ_TIMEOUT if method in READS else WRITE_TIMEOUT
    if run is None:
        done = run_sf(args, input_text=text, timeout=timeout, error=error, terse=terse, log_file=log_file)
    else:
        done = run(args, input_text=text, timeout=timeout)
    out = (done.stdout or "").strip()
    if done.returncode != 0:
        codes = error_codes(out)
        raise error(failure_text(method, path, target_org, codes, out or (done.stderr or "").strip(), terse),
                    error_codes=codes, body=out, returncode=done.returncode)
    if not out:
        return {}
    try:
        return json.loads(out)
    except json.JSONDecodeError as exc:
        raise error(f"Could not parse JSON from 'sf api request rest {method} {path}': {exc}\n"
                    f"Raw output (truncated): {out[:400]}") from exc


def records(path, get):
    """Every record of a query path, page by page. `get` reads one path."""
    found, answer = [], get(path)
    while isinstance(answer, dict):
        found += [r for r in answer.get("records", []) if isinstance(r, dict)]
        following = answer.get("nextRecordsUrl")
        if answer.get("done", True) or not following:
            break
        # An absolute path with its version, which `request` puts back.
        answer = get(following.split("/", 4)[-1] if following.startswith("/services/data/") else following.lstrip("/"))
    return found


class Transport:
    """`request` and `records` bound to one org. `options` go to every `request`, such as `dry_run` or `terse`."""

    def __init__(self, target_org, api_version=API_VERSION, **options):
        self.target_org, self.api_version, self.options = target_org, api_version, options

    def connect(self, method, path, body=None):
        return request(method, path, body, target_org=self.target_org, api_version=self.api_version, **self.options)

    def sobject(self, method, sobject, record_id=None, body=None):
        return self.connect(method, f"sobjects/{sobject}" + (f"/{record_id}" if record_id else ""), body)

    def soql(self, query):
        return records(f"query?q={quote(query)}", lambda path: self.connect("GET", path))
