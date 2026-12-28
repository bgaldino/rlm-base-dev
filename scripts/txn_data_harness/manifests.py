"""Manifest persistence and inspection helpers."""

from __future__ import annotations

import datetime as dt
import errno
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

from .models import Manifest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # scripts/, for the shared helper
from _output_root import output_root  # noqa: E402

__all__ = [
    "ManifestReadError",
    "MANIFEST_DIR",
    "MANIFEST_DIR_ERROR",
    "manifest_dir_problem",
    "manifest_file",
    "save_problem",
    "require_manifest_dir",
    "load_manifest",
    "list_manifests",
    "manifest_path",
    "parse_retention",
    "prune_old_runs",
    "resolve_manifest_path",
    "summarize_manifest",
    "write_json",
    "write_manifest",
]

# Run manifests are also the resume state, so they must not land in a plugin install's cache.
# The folder is fixed once, when this module is imported: from inside a clone it is
# scripts/txn_data_harness/out as always; elsewhere the same relative path sits under the
# current folder (or RLM_OUTPUT_ROOT). A later chdir does not move it, so the prune guard
# below, which compares against this same constant, stays an exact-path check.
#
# If the rule cannot give a folder (an uncreatable RLM_OUTPUT_ROOT, a deleted current folder, a
# run from inside a plugin cache copy) the import must still succeed, so every entry point can
# stop with one line instead of a traceback. MANIFEST_DIR is then a path that cannot exist, so
# nothing is read from or written to it and the prune guard can delete nothing; entry points call
# manifest_dir_problem() first and stop on its message.
_REPO = Path(__file__).resolve().parents[2]
_UNUSABLE_DIR = Path(os.sep) / "rlm-output-root-unavailable" / "scripts" / "txn_data_harness" / "out"
try:
    MANIFEST_DIR = output_root(_REPO) / "scripts" / "txn_data_harness" / "out"
    MANIFEST_DIR_ERROR: OSError | None = None
except OSError as _exc:
    MANIFEST_DIR = _UNUSABLE_DIR
    MANIFEST_DIR_ERROR = _exc


def manifest_dir_problem(create: bool = False) -> str | None:
    """One line saying why run files have nowhere to go, or None when MANIFEST_DIR is usable.

    With ``create=True`` the folder is also made (parents included) and checked for write
    access, so a file in the way at any level, a read-only parent or a permission error shows
    up here, as the same one line, instead of at the first manifest write. Every command that
    starts a new run passes ``create=True`` before its first org call (a resumed run checks its
    own file through :func:`save_problem` instead): a run that creates records in an org
    without a writable manifest leaves nothing to clean them up with.
    """
    if MANIFEST_DIR_ERROR is not None:
        configured = os.environ.get("RLM_OUTPUT_ROOT", "").strip()
        tried = f"RLM_OUTPUT_ROOT={configured}" if configured else "the current folder"
        reason = MANIFEST_DIR_ERROR.strerror or str(MANIFEST_DIR_ERROR)
        return f"cannot choose a folder for run files (tried {tried}): {reason}"
    if not create:
        return None
    try:
        MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
        if not os.access(MANIFEST_DIR, os.W_OK | os.X_OK):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))
    except OSError as exc:
        return (f"cannot create a folder for run files at {MANIFEST_DIR}: "
                f"{exc.strerror or exc}")
    return None


def require_manifest_dir(manifest_dir: Path) -> Path:
    """Return manifest_dir, or raise ValueError with the one-line reason when it is the
    stand-in for "no usable folder". Every read and write of the manifest folder goes through
    here, so a path that merely happens to exist can never be read from or written to."""
    if MANIFEST_DIR_ERROR is not None and manifest_dir == _UNUSABLE_DIR:
        raise ValueError(manifest_dir_problem())
    return manifest_dir


#: Every run id the harness mints starts with this (runner.py), so its run files do too.
RUN_ID_PREFIX = "DEMO-"

_RETENTION_RE = re.compile(r"^\s*(\d+)\s*([smhdw])\s*$", re.IGNORECASE)


def parse_retention(text: str) -> dt.timedelta:
    """Parse a retention window like ``30m``, ``24h``, ``7d``, or ``2w``."""
    match = _RETENTION_RE.match(text or "")
    if not match:
        raise ValueError(f"Invalid retention window: {text!r}")
    value = int(match.group(1))
    if value <= 0:
        raise ValueError("Retention must be greater than zero.")
    unit = match.group(2).lower()
    if unit == "s":
        return dt.timedelta(seconds=value)
    if unit == "m":
        return dt.timedelta(minutes=value)
    if unit == "h":
        return dt.timedelta(hours=value)
    if unit == "d":
        return dt.timedelta(days=value)
    if unit == "w":
        return dt.timedelta(weeks=value)
    raise ValueError(f"Invalid retention unit: {unit!r}")


def write_json(path: Path, payload: Any) -> Path:
    """Write JSON with deterministic layout (indent=2, sort_keys, trailing newline).

    Local helper mirroring the build harness's serialization style so reports and
    manifests are human-diffable, without coupling this package to build_harness.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
    # A replaced file keeps its own permissions (a 0600 manifest holds org data); a new one
    # gets the umask default.
    try:
        os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
    except FileNotFoundError:
        pass
    os.replace(tmp, path)
    return path


def manifest_path(run_id: str, manifest_dir: Path = MANIFEST_DIR) -> Path:
    """Return the canonical manifest path for a run id."""
    return require_manifest_dir(manifest_dir) / f"{run_id}.json"


def manifest_file(m: Manifest, manifest_dir: Path = MANIFEST_DIR) -> Path:
    """The one file every save of ``m`` goes to (checkpoints, final save, unapply)."""
    # A run that was loaded from a manifest file saves back to that same resolved file, always;
    # only a run with no input manifest gets a new file under the output root.
    if m.source_path is not None:
        return m.source_path
    return manifest_path(m.run_id, manifest_dir)


def save_problem(m: Manifest) -> str | None:
    """One line saying why ``m`` cannot be saved where :func:`manifest_file` puts it, or None.

    Resume commands call it before their first org call, so a run whose progress could not be
    recorded never starts a stage.
    """
    if m.source_path is None:
        return manifest_dir_problem(create=True)
    path = m.source_path
    # write_json replaces the file through a sibling temp file, so the folder must be writable;
    # a read-only file is also refused rather than silently replaced.
    if not (os.access(path, os.W_OK) and os.access(path.parent, os.W_OK | os.X_OK)):
        return f"cannot save run files to {path}: {os.strerror(errno.EACCES)}"
    return None


def write_manifest(m: Manifest, manifest_dir: Path = MANIFEST_DIR) -> Path:
    """Atomically write a manifest checkpoint to :func:`manifest_file` and return its path."""
    return write_json(manifest_file(m, manifest_dir), m.to_dict())


def resolve_manifest_path(run_id_or_path: str, manifest_dir: Path = MANIFEST_DIR) -> Path:
    """Resolve either a run id or an explicit manifest path."""
    candidate = Path(run_id_or_path)
    if candidate.exists() or candidate.suffix == ".json":
        return candidate
    return manifest_path(run_id_or_path, manifest_dir)


class ManifestReadError(ValueError):
    """A run file that is missing, cannot be opened or is not one the harness wrote."""


def load_manifest(run_id_or_path: str, manifest_dir: Path = MANIFEST_DIR) -> Manifest:
    """Load a manifest by run id or path.

    A manifest missing the ``kind`` discriminator is rejected with a loud
    error -- ``cli step`` / inspect / report tooling switches on ``kind`` to
    pick the right scenario handler, and a defaulted value would silently
    misroute (e.g. ingest a manifest produced by the ingestion path as a PST
    run). This work has not shipped, so there are no on-disk manifests
    without ``kind``.
    """
    path = resolve_manifest_path(run_id_or_path, manifest_dir)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        raise ManifestReadError(f"cannot read manifest {path}: {exc.strerror or exc}") from exc
    except ValueError as exc:  # not JSON, or not UTF-8
        raise ManifestReadError(f"manifest {path} is not a run file: {exc}") from exc
    if not isinstance(data, dict):
        raise ManifestReadError(f"manifest {path} is not a run file: it holds no JSON object")
    if "kind" not in data:
        raise ManifestReadError(
            f"manifest {path} is missing required 'kind' discriminator; "
            f"regenerate it with the current harness"
        )
    if not isinstance(data["kind"], str):
        raise ManifestReadError(f"manifest {path} is not a run file: 'kind' has the wrong shape")
    if data["kind"] == "sales_transaction":
        raise ManifestReadError(
            "Manifest uses legacy kind 'sales_transaction'. Delete and re-generate."
        )
    try:
        manifest = Manifest.from_dict(data)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ManifestReadError(f"manifest {path} is not a run file: {exc!r}") from exc
    empty = Manifest(run_id="")
    for name in manifest.__dataclass_fields__:
        value, default = getattr(manifest, name), getattr(empty, name)
        block = name in {"settlement", "settlement_baseline"} and value is not None
        if (isinstance(default, list) and not isinstance(value, list)) or (
                block and not isinstance(value, dict)) or (
                name == "lines" and not all(isinstance(line, dict) for line in value)):
            raise ManifestReadError(f"manifest {path} is not a run file: '{name}' has the wrong shape")
    manifest.source_path = path.resolve()
    return manifest


def list_manifests(manifest_dir: Path = MANIFEST_DIR) -> list[Path]:
    """Return known manifest files, newest first.

    Excludes ``<base>-report.json`` batch summaries (see ``report.py``), which
    share the directory but have a different schema and would crash
    ``Manifest.from_dict``.
    """
    require_manifest_dir(manifest_dir)
    if not manifest_dir.exists():
        return []
    return sorted(
        (p for p in manifest_dir.glob("*.json") if not p.name.endswith("-report.json")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def summarize_manifest(m: Manifest) -> dict[str, Any]:
    """Return a compact machine-friendly summary for inspect commands.

    Dispatches to the handler registered for ``m.kind`` so each lifecycle
    surfaces its own shape (PST keeps Opportunity/Quote/Order/usage ids;
    ingestion drops them and adds ``creation_mode``). ``path`` (on-disk
    manifest path) is on every shape so scripted workflows can pipe an
    inspect line into a follow-up resume command.
    """
    # Local import to break the circular handlers -> manifests dependency
    # (handlers/__init__.py imports from this module transitively).
    from .handlers import SCENARIO_HANDLERS

    try:
        handler = SCENARIO_HANDLERS[m.kind]
    except KeyError as exc:
        raise ValueError(
            f"summarize_manifest: unknown kind {m.kind!r}; "
            f"valid: {', '.join(sorted(SCENARIO_HANDLERS))}"
        ) from exc
    return handler.summarize(m)


def _is_safe_manifest_dir(manifest_dir: Path, safe_root: Path = MANIFEST_DIR) -> bool:
    """Guard: ``manifest_dir`` must resolve to ``safe_root`` exactly.

    Prevents a stray ``manifest_dir`` from deleting JSON in an arbitrary path.
    Production always uses the harness's own ``out/`` (the default ``safe_root``);
    tests inject a tmp dir as ``safe_root`` so the guard stays an exact-path check
    rather than a weaker name match.
    """
    return manifest_dir.resolve() == safe_root.resolve()


def prune_old_runs(
    retention: dt.timedelta,
    manifest_dir: Path = MANIFEST_DIR,
    *,
    dry_run: bool = True,
    now: dt.datetime | None = None,
    safe_root: Path = MANIFEST_DIR,
) -> list[Path]:
    """Delete the harness's own run files older than ``retention``; return their paths.

    This harness writes flat per-run ``DEMO-<timestamp>[-NNN].json`` manifests and
    ``DEMO-<timestamp>-report.json`` batch reports (not run subdirs), so this matches those
    files, not any ``*.json`` another tool left in the folder. With ``dry_run=True`` (default) it
    reports what *would* be removed without deleting. Refuses any ``manifest_dir``
    that does not resolve to ``safe_root`` (the harness's own ``out/`` in
    production; an injected tmp dir under test).
    """
    if retention <= dt.timedelta(0):
        raise ValueError("Retention must be greater than zero.")
    if MANIFEST_DIR_ERROR is not None:
        raise ValueError(manifest_dir_problem())
    if not _is_safe_manifest_dir(manifest_dir, safe_root):
        raise ValueError(
            f"Refusing to prune unexpected directory: {manifest_dir}. "
            f"Expected the harness output dir {safe_root}."
        )
    if not manifest_dir.exists():
        return []

    reference = now or dt.datetime.now(dt.timezone.utc)
    cutoff = reference.timestamp() - retention.total_seconds()
    removed: list[Path] = []
    for candidate in sorted(manifest_dir.glob(f"{RUN_ID_PREFIX}*.json")):
        if candidate.is_symlink() or not candidate.is_file():
            continue
        try:
            modified = candidate.stat().st_mtime
        except OSError:
            continue
        if modified >= cutoff:
            continue
        if not dry_run:
            try:
                candidate.unlink()
            except OSError:
                continue
        removed.append(candidate)
    return removed
