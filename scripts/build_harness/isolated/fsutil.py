"""Private host state shared by the coordinator and read-only observers."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

RUN_ID = re.compile(r"^run-[0-9a-f]{32}$")


def builds_base():
    # Resolve the operator-selected home once so a symlinked home does not
    # make otherwise private artifact paths appear to cross a link boundary.
    return Path.home().resolve() / ".rlm-builds"


def jobs_root():
    return builds_base() / "runs"


def digest(directory):
    return hashlib.sha256((directory / "job.json").read_bytes()).hexdigest()


def atomic_write_json(path: Path, payload) -> None:
    """Publish private JSON only after a complete write on the same filesystem."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def regular(path: Path) -> bool:
    """Require every existing component to be a non-symlink; never follow links."""
    try:
        absolute = path.absolute()
        current = Path(absolute.anchor)
        for part in absolute.parts[1:]:
            current = current / part
            if current.is_symlink():
                return False
        return True
    except OSError:
        return False


def load_json(path: Path) -> dict | None:
    if not regular(path):
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None
