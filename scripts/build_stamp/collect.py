"""Collect the values of a stamp: git, org identity, toolchain, run context, feature flags.

Everything shells out through an injectable ``runner`` (``subprocess.run`` signature) so
tests need no repository, org or network. Git is read with ``git -C <repo_root>``, never from
the process cwd. Git remote URLs, checkout paths and the dev hub username are never recorded;
the one URL kept is the CI run link built from the standard ``GITHUB_*`` variables.
"""
import hashlib
import json
import os
import platform
import re
import shlex
import subprocess
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional

from .model import BuildStamp, BuildStampError, normalize_datetime

# Regenerated during the build, so never counts as dirty.
BUILD_OUTPUT_PATHS = ("unpackaged/post_ux/",)
MAX_DIRTY_PATHS = 50
# Matched against the key lower-cased with ``-``, ``_``, ``.`` and spaces removed, so
# ``api-key``, ``API_KEY`` and ``apiKey`` are all caught.
SECRET_KEY_FRAGMENTS = (
    "token", "secret", "password", "passwd", "credential", "key", "auth",
    "session", "cookie", "bearer", "jwt", "signature", "pwd",
)
ENV_RUN_ID = "RLM_BUILD_RUN_ID"
ENV_SCENARIO = "RLM_BUILD_SCENARIO"
ENV_STARTED_AT = "RLM_BUILD_STARTED_AT"
ENV_START_COMMIT = "RLM_BUILD_START_COMMIT"
ENV_START_DIRTY = "RLM_BUILD_START_DIRTY"


def run_cmd(command: List[str], runner=None, timeout: int = 60, cwd: Optional[str] = None):
    """Run a command; return the CompletedProcess. Missing binary and timeout become BuildStampError."""
    runner = runner or subprocess.run
    try:
        return runner(command, capture_output=True, text=True, check=False, timeout=timeout, cwd=cwd)
    except FileNotFoundError:
        raise BuildStampError(f"{command[0]} not found. Ensure it is installed and in PATH.")
    except subprocess.TimeoutExpired:
        raise BuildStampError(f"{shlex.join(command)} timed out after {timeout} seconds.")


def sf_json(args: List[str], runner=None, timeout: int = 120, cwd: Optional[str] = None,
            check: bool = True) -> Dict[str, Any]:
    """Run ``sf <args> --json`` and return the parsed output. With ``check``, a non-zero status raises."""
    command = ["sf"] + list(args) + ["--json"]
    result = run_cmd(command, runner, timeout=timeout, cwd=cwd)
    try:
        output = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise BuildStampError(
            f"sf returned invalid JSON.\nExit code: {result.returncode}\n"
            f"Stdout: {(result.stdout or '')[:500]}\nStderr: {(result.stderr or '')[:500]}"
        )
    if isinstance(output, list):
        # `sf plugins --json` prints a bare list, not the usual {"status", "result"} envelope.
        if check and result.returncode != 0:
            raise BuildStampError("sf command failed")
        return {"status": result.returncode, "result": output}
    if not isinstance(output, dict):
        raise BuildStampError(f"sf returned an unexpected JSON value ({type(output).__name__})")
    if check and output.get("status", result.returncode) != 0:
        raise BuildStampError(str(output.get("message") or "sf command failed"))
    return output


# ---------------------------------------------------------------- git

def _git(repo_root: str, args: List[str], runner=None, strip: bool = True) -> str:
    command = ["git", "-C", str(repo_root)] + list(args)
    result = run_cmd(command, runner, timeout=30)
    if result.returncode != 0:
        raise BuildStampError(f"git command failed: {shlex.join(command)}\n{result.stderr}")
    return result.stdout.strip() if strip else result.stdout


def dirty_paths(porcelain_z: str) -> List[str]:
    """Repo-relative paths from ``git status --porcelain -z`` that are not build output.

    Entries are ``XY <path>`` separated by NUL, never C-quoted; a rename or copy is followed
    by its source path as a separate entry. A rename across the build-output boundary, either
    way, still counts.
    """
    entries = porcelain_z.split("\0")
    out: List[str] = []
    index = 0
    while index < len(entries):
        entry = entries[index]
        index += 1
        if not entry.strip():
            continue
        status, paths = entry[:2], [entry[3:]]
        if "R" in status or "C" in status:
            if index < len(entries):
                paths.append(entries[index])
            index += 1
        for path in paths:
            if path and not any(path.startswith(bp) for bp in BUILD_OUTPUT_PATHS):
                if path not in out:
                    out.append(path)
    return out


def real_repo_root(repo_root: str) -> str:
    """The checkout git should read. The harness workspace symlinks every entry of the
    checkout, ``.git`` included, so git run there reports the whole symlinked tree as dirty."""
    dot_git = os.path.join(str(repo_root), ".git")
    if os.path.islink(dot_git):
        return os.path.dirname(os.path.realpath(dot_git))
    return str(repo_root)


def collect_git(repo_root: str, runner=None) -> Dict[str, Any]:
    repo_root = real_repo_root(repo_root)
    commit = _git(repo_root, ["rev-parse", "HEAD"], runner)
    branch = _git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"], runner)
    if branch == "HEAD":
        try:
            branch = _git(repo_root, ["describe", "--tags", "--exact-match", "HEAD"], runner)
        except BuildStampError:
            branch = f"detached@{commit[:7]}"
    paths = dirty_paths(_git(repo_root, ["status", "--porcelain", "-z"], runner, strip=False))
    info: Dict[str, Any] = {"commit": commit, "branch": branch, "dirty": bool(paths)}
    if paths:
        exclude = [f":(exclude){p.rstrip('/')}" for p in BUILD_OUTPUT_PATHS]
        diff = _git(repo_root, ["diff", "HEAD", "--", "."] + exclude, runner, strip=False)
        info["dirty_count"] = len(paths)
        info["dirty_paths"] = paths[:MAX_DIRTY_PATHS]
        info["diff_sha256"] = hashlib.sha256(diff.encode("utf-8")).hexdigest()
    return info


# ---------------------------------------------------------------- flags

def is_potential_secret_key(key: str) -> bool:
    lower = re.sub(r"[-_.\s]", "", str(key).lower())
    return any(frag in lower for frag in SECRET_KEY_FRAGMENTS)


_WIN_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")


def flags_from_custom(custom: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """Scalar ``project.custom`` values only (no lists or dicts).

    Secret-looking keys are redacted, and so is any text value that looks like a URL or a
    filesystem path, whatever its key.
    """
    def redact(key: str, value: Any) -> Any:
        if is_potential_secret_key(key):
            return "[REDACTED]"
        if isinstance(value, str) and ("://" in value or value.startswith(("/", "~", "\\")) or _WIN_PATH_RE.match(value)):
            return "[REDACTED]"
        return value

    return {k: redact(k, v) for k, v in (custom or {}).items() if not isinstance(v, (list, dict))}


def load_custom_from_file(path: str) -> Dict[str, Any]:
    """``project.custom`` from a cumulusci.yml (``--flags-from``)."""
    import yaml
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return ((data.get("project") or {}).get("custom")) or {}


# ---------------------------------------------------------------- org

def _fetch_text(url: str) -> str:
    if not url.startswith("https://"):
        raise BuildStampError("release lookup needs an https URL")
    with urllib.request.urlopen(url, timeout=10) as resp:  # noqa: S310 - https only, no credentials sent
        return resp.read(65536).decode("utf-8", "replace")


_RELEASE_RE = re.compile(r"\b(Spring|Summer|Winter)\s*['\u2019]?\s*(\d{2})\b", re.I)


_RELEASE_NAME_RE = re.compile(r"ReleaseName\s*=\s*(\d{3}\.\d+)")


def parse_release(text: str) -> Optional[str]:
    numbered = _RELEASE_NAME_RE.search(text or "")
    if numbered:
        return numbered.group(1)
    match = _RELEASE_RE.search(text or "")
    if match:
        return f"{match.group(1).capitalize()} '{match.group(2)}"
    return None


def resolve_org_release(instance_url: Optional[str], http_get: Optional[Callable[[str], str]] = None) -> str:
    """Org release from ``<instance_url>/releaseVersion.jsp``; ``unknown`` when it can't be read."""
    if not instance_url:
        return "unknown"
    try:
        text = (http_get or _fetch_text)(instance_url.rstrip("/") + "/releaseVersion.jsp")
    except Exception:  # noqa: BLE001 - a network or parse failure must not fail a stamp
        return "unknown"
    return parse_release(text) or "unknown"


_ORG_ID_RE = re.compile(r"^00D[A-Za-z0-9]{12,15}$")


def collect_org(target_org: str, runner=None, http_get=None) -> Dict[str, Any]:
    """Org identity. A value that can't be resolved is left out and named in ``unresolved``."""
    out: Dict[str, Any] = {}
    unresolved: List[str] = []
    display: Dict[str, Any] = {}
    try:
        display = sf_json(["org", "display", "--target-org", target_org], runner).get("result") or {}
    except BuildStampError:
        unresolved.append("org_display")
    instance_url = display.get("instanceUrl")
    org_id = None
    try:
        rows = (sf_json(["data", "query", "--query",
                        "SELECT Id, OrganizationType, InstanceName, IsSandbox FROM Organization",
                        "--target-org", target_org], runner).get("result") or {}).get("records") or []
        if rows:
            org_id = rows[0].get("Id")
            out["org_type"] = rows[0].get("OrganizationType")
            out["instance"] = rows[0].get("InstanceName")
            out["is_sandbox"] = rows[0].get("IsSandbox")
    except BuildStampError:
        unresolved.append("organization")
    org_id = org_id or display.get("id")
    result: Dict[str, Any] = {"original_org_id": org_id}
    if display.get("createdDate"):
        out["created"] = normalize_datetime(display["createdDate"]) or display["createdDate"]
    if display.get("expirationDate"):
        out["expires"] = display["expirationDate"]
    hub = display.get("devHubId")
    dev_hub_org_id = None
    if hub:
        if _ORG_ID_RE.match(str(hub)):
            dev_hub_org_id = hub
        else:
            try:  # `devHubId` is the dev hub's username; resolve it, never store it
                hub_info = sf_json(["org", "display", "--target-org", str(hub)], runner).get("result") or {}
                dev_hub_org_id = hub_info.get("id")
            except BuildStampError:
                unresolved.append("dev_hub_org_id")
    result["dev_hub_org_id"] = dev_hub_org_id
    result["release"] = resolve_org_release(instance_url, http_get)
    if unresolved:
        out["unresolved"] = unresolved
    result["extra"] = {k: v for k, v in out.items() if v is not None}
    return result


# ---------------------------------------------------------------- toolchain

def collect_toolchain(repo_root: str, api_version: Optional[str] = None, runner=None,
                      offline: bool = False) -> Dict[str, Any]:
    tc: Dict[str, Any] = {"python": platform.python_version()}
    try:
        from importlib import metadata
        tc["cci"] = metadata.version("cumulusci")
    except Exception:  # noqa: BLE001 - CumulusCI is optional for this module
        pass
    if not api_version:
        try:
            with open(os.path.join(str(repo_root), "sfdx-project.json"), encoding="utf-8") as f:
                api_version = json.load(f).get("sourceApiVersion")
        except (OSError, ValueError):
            api_version = None
    if api_version:
        tc["api_version"] = str(api_version).lstrip("v")
    if offline:
        return tc
    try:
        out = run_cmd(["sf", "--version"], runner, timeout=30).stdout or ""
        match = re.search(r"@salesforce/cli/(\S+)", out)
        if match:
            tc["sf"] = match.group(1)
    except BuildStampError:
        pass
    try:
        plugins = sf_json(["plugins"], runner, timeout=60).get("result") or []
        for plugin in plugins if isinstance(plugins, list) else []:
            if isinstance(plugin, dict) and plugin.get("name") == "sfdmu":
                tc["sfdmu"] = plugin.get("version")
    except BuildStampError:
        pass
    return tc


# ---------------------------------------------------------------- run context

def collect_run(env: Mapping[str, str]) -> Dict[str, Any]:
    run: Dict[str, Any] = {}
    for key, name in (("run_id", ENV_RUN_ID), ("scenario", ENV_SCENARIO)):
        if env.get(name):
            run[key] = env[name]
    server, repo, run_id = env.get("GITHUB_SERVER_URL"), env.get("GITHUB_REPOSITORY"), env.get("GITHUB_RUN_ID")
    if server and repo and run_id:
        run["github_run_url"] = f"{server}/{repo}/actions/runs/{run_id}"
    return run


def collect_stamp(repo_root: str, target_org: Optional[str] = None, *, flow: str = "manual",
                  custom: Optional[Mapping[str, Any]] = None, org_shape: Optional[str] = None,
                  api_version: Optional[str] = None, env: Optional[Mapping[str, str]] = None,
                  runner=None, now: Optional[datetime] = None, offline: bool = False,
                  http_get=None) -> BuildStamp:
    """Gather everything a stamp records.

    ``offline`` makes no ``sf`` call and no network request (used by ``write --dry-run``);
    org identity and the sf/sfdmu versions are then left empty. Git failures raise
    ``BuildStampError``; org and toolchain lookups that fail leave their value empty.
    """
    env = os.environ if env is None else env
    now = now or datetime.now(timezone.utc)
    info = collect_git(repo_root, runner)
    git = {k: v for k, v in info.items() if k not in ("commit", "branch", "dirty")}
    start_commit = env.get(ENV_START_COMMIT)
    if start_commit:
        git["start_commit"] = start_commit
        git["commit_drift"] = start_commit != info["commit"]
    if env.get(ENV_START_DIRTY) not in (None, ""):
        git["dirty_at_start"] = str(env[ENV_START_DIRTY]).strip().lower() in ("1", "true", "yes")
    org_part: Dict[str, Any] = {}
    if target_org and not offline:
        org_part = collect_org(target_org, runner, http_get)
    stamp = BuildStamp(
        commit=info["commit"], branch=info["branch"], dirty=info["dirty"],
        flow=flow or "manual", org_shape=org_shape or None,
        org_release=org_part.get("release"),
        original_org_id=org_part.get("original_org_id"),
        dev_hub_org_id=org_part.get("dev_hub_org_id"),
        started_at=normalize_datetime(env.get(ENV_STARTED_AT)),
        stamped_at=now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        flags=flags_from_custom(custom),
        git=git, org=dict(org_part.get("extra") or {}),
        toolchain=collect_toolchain(repo_root, api_version, runner, offline=offline),
        run=collect_run(env),
    )
    return stamp
