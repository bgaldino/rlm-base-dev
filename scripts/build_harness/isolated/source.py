"""Capture a repository source tree into an isolated, regular Git clone."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

from scripts.build_harness.harness.task_events import EVENT_ID


_PRIVATE_PARTS = {
    ".git",
    "__pycache__",
    ".venv",
    ".venv-ui",
    "node_modules",
    ".cci",
    ".mcp.json",
    ".localdevserver",
    ".metadata-backups",
    ".aws",
    ".codex",
    ".env",
    ".env.local",
    ".sf",
    ".sfdx",
    ".cumulusci",
    ".mcp-state",
    ".readback",
    ".access",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    ".ssh",
    ".gnupg",
    ".kube",
    ".docker",
    "credentials.json",
}
_PRIVATE_PREFIXES = (
    ".agents/artifacts",
    ".claude/worktrees",
    ".codex/worktrees",
    ".harness",
    "datasets/bre",
    "datasets/dx",
    "robot/rlm-base/results",
    "force-app/main/default/aiEvaluationDefinitions",
    "tmp-metadata",
    "retrieved_rlm_bundle",
    "extracted",
    "postman/archive",
)
# An uncommitted file reaches the worker, and changed_files only lists it for review, so
# this list is the guard. Keep it to names that only ever hold a secret: a broad pattern
# such as *credentials* would also drop the repo's own externalCredentials metadata.
_PRIVATE_GLOBS = (".env.*", "*.key", "*.pem", "*.p12", "*.pfx", "*.previous", "*.tmp", "*.bak",
                  "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", "*.jks", "*.keystore", "*.kdbx",
                  "*.sfdx-url*", "*sfdxurl*", "*authurl*", "*auth-url*", "*auth_url*")


def _git_env() -> dict[str, str]:
    """Use only Git's built-ins and avoid inherited repository/config overrides."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_ALLOW_PROTOCOL"] = "file"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    result = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args],
        cwd=repo, env=_git_env(), stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, check=False,
    )
    if check and result.returncode:
        message = result.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {message}")
    return result


def _excluded(rel: str) -> bool:
    path = PurePosixPath(rel.casefold())
    if any(a == ".agents" and b.startswith("artifacts") for a, b in zip(path.parts, path.parts[1:])):
        return True
    if any(part in _PRIVATE_PARTS for part in path.parts):
        return True
    if any(path.is_relative_to(prefix.casefold()) for prefix in _PRIVATE_PREFIXES):
        return True
    return any(fnmatch.fnmatchcase(part, pattern) for part in path.parts for pattern in _PRIVATE_GLOBS)


def _safe_rel(value: bytes | str) -> str:
    rel = os.fsdecode(value).replace(os.sep, "/")
    path = PurePosixPath(rel)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError(f"unsafe repository path: {rel!r}")
    return rel


def _resolve_commit(source: Path, ref: str | None) -> tuple[str, str | None]:
    target = ref or "HEAD"
    commit = _git(source, "rev-parse", "--verify", "--end-of-options", f"{target}^{{commit}}").stdout.decode().strip()
    if len(commit) != 40 or any(ch not in "0123456789abcdef" for ch in commit.lower()):
        raise ValueError("source commit is not a 40-character SHA-1")
    branch_result = _git(source, "symbolic-ref", "--quiet", "--short", "HEAD", check=False)
    branch = branch_result.stdout.decode().strip() if branch_result.returncode == 0 else None
    if ref and ref != "HEAD":
        # A requested ref describes the captured source; report it only when it is a local branch.
        name = ref.removeprefix("refs/heads/")
        candidate = _git(source, "show-ref", "--verify", "--hash", f"refs/heads/{name}", check=False)
        branch = name if candidate.stdout.decode().strip() == commit else None
    return commit.lower(), branch or None


def _is_current_head(source: Path, ref: str | None, commit: str) -> bool:
    """Treat aliases for the checked-out commit as current HEAD for local overlays."""
    if ref in (None, "HEAD"):
        return True
    is_sha = isinstance(ref, str) and re.fullmatch(r"[0-9a-fA-F]{40}", ref)
    return bool(is_sha and commit == _resolve_commit(source, None)[0])


_PROFILE_PATH = "scripts/build_harness/scenarios.json"


def read_source_file(source: str | Path, ref: str | None, include_local: bool, relative_path: str) -> bytes:
    """Read one known data file without executing code from the selected checkout."""
    if relative_path not in {_PROFILE_PATH, "cumulusci.yml"}:
        raise ValueError("Unexpected build configuration path.")
    root = Path(source).expanduser().resolve(strict=True)
    commit, _branch = _resolve_commit(root, None if ref == "HEAD" else ref)
    if include_local and not _is_current_head(root, ref, commit):
        raise ValueError("include_local is supported only with the current HEAD")
    tree_entry = _git(root, "ls-tree", commit, "--", relative_path).stdout.decode("utf-8", "replace").strip()
    if not tree_entry:
        raise ValueError("Selected source has no configuration file.")
    mode = tree_entry.split(maxsplit=1)[0]
    if mode not in {"100644", "100755"}:
        raise ValueError("Configuration file must be a regular file, not a symlink.")
    payload = _git(root, "show", f"{commit}:{relative_path}").stdout

    if include_local:
        local_path = root / relative_path
        cursor = root
        for part in relative_path.split("/"):
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError("Local configuration path contains a symlink.")
        diff_status = _git(root, "diff", "--quiet", "HEAD", "--", relative_path, check=False).returncode
        if diff_status not in {0, 1}:
            raise ValueError("Could not check local build profile edits.")
        changed = diff_status == 1
        untracked = bool(_git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", relative_path).stdout)
        if changed or untracked:
            if not local_path.is_file():
                raise ValueError("Local configuration file is missing or is not a regular file.")
            payload = local_path.read_bytes()

    return payload


def load_profiles(source: str | Path, ref: str | None = None, include_local: bool = False) -> list[str]:
    """Read scenario names from a selected commit without importing source code."""
    payload = read_source_file(source, ref, include_local, _PROFILE_PATH)
    try:
        document = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"Could not read build profiles: {exc}") from exc
    rows = document.get("scenarios") if isinstance(document, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Build profile file must contain a scenarios list.")
    names = []
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("scenario_id"), str):
            name = row["scenario_id"]
            if EVENT_ID.fullmatch(name):
                names.append(name)
    return sorted(set(names), key=str.casefold)


DEFAULT_EXCLUDES = Path(__file__).resolve().parents[3] / "config/isolated-build-excludes.txt"


def read_exclusions(path: Path | None) -> tuple[str, ...]:
    """Literal repository-relative directory names, independent of Git ignore syntax."""
    if path is None:
        return ()
    excluded = set()
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        name = raw.strip().removesuffix("/")
        if not raw.strip() or name.startswith("#"):
            continue
        parts = name.split("/")
        if any(not re.fullmatch(r"[a-zA-Z0-9._-]+", part)
               or part.casefold() in {".", "..", ".git"} for part in parts):
            raise ValueError(f"Invalid directory in {path.name} line {number}")
        excluded.add(name)
    return tuple(sorted(excluded))


def _excludes_file_args(source: Path) -> tuple[str, ...]:
    """Honor the source's effective ignore file without enabling global Git settings for capture."""
    env = _git_env()
    for key in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM"):
        if key in os.environ:
            env[key] = os.environ[key]
        else:
            env.pop(key)
    result = subprocess.run(
        ["git", "config", "--null", "--path", "--get", "core.excludesFile"],
        cwd=source, env=env, capture_output=True, check=False,
    )
    if result.returncode == 1:  # No explicit setting. Git still applies its default ignore file.
        return ()
    if result.returncode or not result.stdout.endswith(b"\0"):
        raise RuntimeError("Cannot determine Git ignore settings for local capture")
    return ("-c", "core.excludesFile=" + os.fsdecode(result.stdout[:-1]))


def _working_changes(source: Path, exclusions: tuple[str, ...]) -> tuple[list[str], str]:
    changed = _git(
        source, "diff", "--no-ext-diff", "--no-textconv", "--name-only", "--no-renames", "-z", "HEAD", "--"
    ).stdout.split(b"\0")
    untracked = _git(
        source, *_excludes_file_args(source), "ls-files", "--others", "--exclude-standard", "-z"
    ).stdout.split(b"\0")
    paths = {_safe_rel(item) for item in (*changed, *untracked) if item}
    eligible = sorted(
        rel for rel in paths
        if not _excluded(rel) and not rel.startswith("unpackaged/post_ux/")
        and not any(rel.startswith(name + "/") for name in exclusions)
        and not _inside_nested_worktree(source, rel)
    )
    return eligible, _status_fingerprint(source, eligible)


def _inside_nested_worktree(root: Path, rel: str) -> bool:
    """Do not capture contents below an embedded repository/worktree boundary."""
    cursor = root
    for part in PurePosixPath(rel).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            if cursor != root / rel:
                raise ValueError(f"Local change traverses a symlink: {rel}")
            break
        marker = cursor / ".git"
        if marker.exists() or marker.is_symlink():
            return True
    return False


def _status_fingerprint(source: Path, paths: list[str]) -> str:
    h = hashlib.sha256()
    for rel in paths:
        path = source / rel
        h.update(rel.encode("utf-8", "surrogateescape") + b"\0")
        try:
            info = path.lstat()
        except FileNotFoundError:
            h.update(b"deleted\0")
            continue
        if stat.S_ISLNK(info.st_mode):
            target = os.readlink(path)
            h.update(b"link\0" + os.fsencode(target) + b"\0")
        elif stat.S_ISREG(info.st_mode):
            h.update(b"file\0" + (b"x" if info.st_mode & 0o111 else b"-") + b"\0")
            with path.open("rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    h.update(chunk)
        elif stat.S_ISDIR(info.st_mode):
            h.update(b"directory\0")
        else:
            raise ValueError(f"unsupported local file type: {rel}")
    return h.hexdigest()


def _apply_local_changes(source: Path, destination: Path, paths: list[str]) -> None:
    source_root = source.resolve()
    for rel in paths:
        src = source / rel
        dst = destination / rel
        # Never traverse a symlink in the destination's parent path.
        cursor = destination
        for part in PurePosixPath(rel).parts[:-1]:
            cursor = cursor / part
            if cursor.is_symlink():
                raise ValueError(f"local change traverses a repository symlink: {rel}")
        try:
            info = src.lstat()
        except FileNotFoundError:
            if dst.is_dir() and not dst.is_symlink():
                shutil.rmtree(dst)
            else:
                dst.unlink(missing_ok=True)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if stat.S_ISLNK(info.st_mode):
            target = os.readlink(src)
            resolved = (src.parent / target).resolve(strict=False)
            if not resolved.is_relative_to(source_root):
                raise ValueError(f"local symlink escapes the source repository: {rel} -> {target}")
            if dst.is_dir() and not dst.is_symlink():
                shutil.rmtree(dst)
            else:
                dst.unlink(missing_ok=True)
            os.symlink(target, dst)
        elif stat.S_ISREG(info.st_mode):
            if dst.is_dir() and not dst.is_symlink():
                shutil.rmtree(dst)
            elif dst.exists() or dst.is_symlink():
                dst.unlink()
            with src.open("rb") as reader, dst.open("xb") as writer:
                shutil.copyfileobj(reader, writer)
            dst.chmod(0o755 if info.st_mode & 0o111 else 0o644)
        else:
            raise ValueError(f"unsupported local file type: {rel}")


def _copy_commit(source: Path, destination: Path, commit: str, exclusions: tuple[str, ...]) -> None:
    # A shallow fetch of a file:// URL copies only this commit's reachable objects.
    # Git init avoids copying source config, hooks, alternates, refs or filter settings.
    _git(source.parent, "init", "--quiet", str(destination))
    _git(destination, "fetch", "--no-tags", "--depth=1", source.as_uri(), commit)
    # A gitlink would otherwise become a silent, empty source directory.
    entries = _git(destination, "ls-tree", "-rz", "FETCH_HEAD").stdout.split(b"\0")
    if any(entry.startswith(b"160000 ") for entry in entries):
        raise ValueError("Nested Git repositories are unsupported")
    if exclusions:
        # Sparse checkout leaves all tracked blobs in .git. Apply the secret
        # guard to every tracked path, including ones we never materialize.
        for entry in entries:
            if entry:
                rel = _safe_rel(entry.split(b"\t", 1)[1])
                if _excluded(rel):
                    raise ValueError(f"Private or generated path in captured source: {rel}")
        patterns = "/*\n" + "".join(f"!/{name}/\n" for name in exclusions)
        _git(destination, "config", "core.sparseCheckout", "true")
        _git(destination, "config", "core.sparseCheckoutCone", "false")
        info = destination / ".git/info"
        info.mkdir(exist_ok=True)
        (info / "sparse-checkout").write_text(patterns, encoding="utf-8")
    _git(destination, "checkout", "--detach", "FETCH_HEAD")
    _git(destination, "remote", "add", "origin", "https://github.com/bgaldino/rlm-base-dev")
    alternates = destination / ".git" / "objects" / "info" / "alternates"
    if alternates.exists():
        raise RuntimeError("captured clone unexpectedly depends on external Git objects")
    _git(destination, "config", "core.hooksPath", os.devnull)
    _git(destination, "config", "core.autocrlf", "false")
    _git(destination, "config", "core.filemode", "true")


def clone_tree(source: Path, destination: Path) -> None:
    """Copy a sealed tree, including Git, with private inodes and copy-on-write where available."""
    if source.is_symlink() or not source.is_dir() or destination.resolve().is_relative_to(source.resolve()):
        raise ValueError("Expected a regular source tree and a separate destination")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)

    # Stage beside work/ so a failed native copy cannot pollute the fallback.
    # Never use hard links or Git alternates: the worker can write its entire tree.
    with tempfile.TemporaryDirectory(prefix=".cloning-", dir=destination.parent) as tmp:
        staged = Path(tmp) / "tree"
        options = {"darwin": ["-cR", "-pP"], "linux": ["-a", "--reflink=auto"]}.get(sys.platform)
        if options:
            try:
                subprocess.run(["/bin/cp", *options, source.absolute(), staged], check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.CalledProcessError):
                # Missing cp, non-GNU userland, or a filesystem without clone support.
                options = None
        if not options:
            staged = Path(tmp) / "copy"
            shutil.copytree(source, staged, symlinks=True)

        # Reserve the destination atomically, even if a second writer raced us.
        destination.mkdir()
        try:
            staged.replace(destination)
        except OSError:
            destination.rmdir()
            raise


def tree_digest(root: Path) -> str:
    """Return a deterministic SHA-256 over regular files, symlinks and modes."""
    root = Path(root)
    if not root.is_dir():
        raise ValueError(f"tree root is not a directory: {root}")
    h = hashlib.sha256()
    entries = sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix())
    for path in entries:
        rel = path.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue
        # Removing a tracked secret from the checkout would still leave it in
        # the worker's Git object store. Reject the snapshot as a whole.
        if _excluded(rel):
            raise ValueError(f"Private or generated path in captured source: {rel}")
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            h.update(b"d\0" + rel.encode("utf-8", "surrogateescape") + b"\0")
        elif stat.S_ISLNK(info.st_mode):
            target = os.readlink(path)
            resolved = (path.parent / target).resolve(strict=False)
            if os.path.isabs(target) or not resolved.is_relative_to(root.resolve()):
                raise ValueError(f"symlink escapes captured tree: {rel} -> {target}")
            h.update(b"l\0" + rel.encode("utf-8", "surrogateescape") + b"\0" + os.fsencode(target) + b"\0")
        elif stat.S_ISREG(info.st_mode):
            h.update(b"f\0" + rel.encode("utf-8", "surrogateescape") + b"\0")
            h.update(b"x\0" if info.st_mode & 0o111 else b"-\0")
            h.update(info.st_size.to_bytes(8))
            with path.open("rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    h.update(chunk)
            h.update(b"\0")
        else:
            raise ValueError(f"unsupported file type in captured tree: {rel}")
    return h.hexdigest()


def git_control_digest(root: Path) -> str:
    """Seal Git config, hooks and alternates without hashing the object database."""
    git_dir = Path(root) / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir():
        raise ValueError("captured Git metadata is not a regular directory")
    h = hashlib.sha256()
    selected = [git_dir / "config", git_dir / "objects/info/alternates"]
    hooks = git_dir / "hooks"
    if hooks.exists() or hooks.is_symlink():
        if hooks.is_symlink() or not hooks.is_dir():
            raise ValueError("captured Git hooks are not a regular directory")
        selected.extend(sorted(hooks.rglob("*"), key=lambda item: item.relative_to(git_dir).as_posix()))
    for path in selected:
        if not path.exists() and not path.is_symlink():
            continue
        rel = path.relative_to(git_dir).as_posix()
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(f"symlink in captured Git controls: {rel}")
        if stat.S_ISDIR(info.st_mode):
            h.update(b"d\0" + rel.encode() + b"\0")
        elif stat.S_ISREG(info.st_mode):
            h.update(b"f\0" + rel.encode() + b"\0")
            h.update(b"x\0" if info.st_mode & 0o111 else b"-\0")
            h.update(info.st_size.to_bytes(8))
            with path.open("rb") as handle:
                while chunk := handle.read(1024 * 1024):
                    h.update(chunk)
            h.update(b"\0")
        else:
            raise ValueError(f"unsupported file type in captured Git controls: {rel}")
    return h.hexdigest()


def capture_source(
    source: Path,
    destination: Path,
    *,
    ref: str | None = None,
    include_local: bool = False,
    exclude_file: Path | None = DEFAULT_EXCLUDES,
) -> dict[str, Any]:
    """Freeze a commit and optionally the eligible final working-tree edits.

    ``destination`` must not exist. Local edits are captured only when selecting
    the source's current HEAD; ignored and private/output paths are always omitted.
    """
    source = Path(source).resolve()
    destination = Path(destination).absolute()
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f"capture destination already exists: {destination}")
    if not source.is_dir() or _git(source, "rev-parse", "--show-toplevel").stdout.decode().strip() != str(source):
        raise ValueError(f"source must be a Git worktree root: {source}")
    exclusions = read_exclusions(exclude_file)
    commit, branch = _resolve_commit(source, None if ref == "HEAD" else ref)
    if include_local and not _is_current_head(source, ref, commit):
        raise ValueError("include_local is supported only with the current HEAD")
    changed: list[str] = []
    before = ""
    if include_local:
        changed, before = _working_changes(source, exclusions)

    # Reserve the path atomically. A concurrent capture fails instead of sharing a destination.
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.mkdir()
    try:
        _copy_commit(source, destination, commit, exclusions)
        if include_local:
            _apply_local_changes(source, destination, changed)
            after_paths, after = _working_changes(source, exclusions)
            if after_paths != changed or after != before or _status_fingerprint(destination, changed) != after:
                raise RuntimeError("source changed while capture was running; capture discarded")
        if (ref in (None, "HEAD") or
                (isinstance(ref, str) and re.fullmatch(r"[0-9a-fA-F]{40}", ref))) and \
                _resolve_commit(source, None)[0] != commit:
            raise RuntimeError("source HEAD changed while capture was running; capture discarded")
        digest = tree_digest(destination)
        return {
            "commit": commit,
            "ref": ref or "HEAD",
            "branch": branch,
            "worktree": str(source),
            "digest": digest,
            "git_digest": git_control_digest(destination),
            "changed_files": changed,
            "excluded_directories": list(exclusions),
            "include_local": bool(include_local),
        }
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise
