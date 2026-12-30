"""Shared utilities for CCI tasks that invoke Robot Framework setup tests."""

from datetime import datetime
from pathlib import Path
from typing import List, Optional

try:
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    TaskOptionsError = Exception  # type: ignore

MIN_URLLIB3_VERSION = (2, 6, 3)

_URLLIB3_FIX = (
    "Upgrade urllib3 in this environment "
    '(e.g. pip install "urllib3>=2.6.3" or pip install -r robot/requirements.txt). '
    "See docs/guides/org-operations.md#troubleshooting for details."
)

_URLLIB3_ROOT_CAUSE = (
    "urllib3 {ver} is below the minimum required version {min_ver}. "
    "Older urllib3 1.x releases have known security vulnerabilities (CVE-2026-21441 and others)."
)


def _parse_version(ver_str: str) -> tuple:
    """Parse a dotted version string into a tuple of ints for comparison."""
    parts = []
    for part in ver_str.split("."):
        try:
            parts.append(int(part))
        except (ValueError, AttributeError):
            break
    return tuple(parts)


def check_urllib3_for_robot(task_name: str = "") -> None:
    """Warn if urllib3 is below the minimum required version (2.6.3).

    Pass ``task_name`` (e.g. ``"EnableDocumentBuilderToggle"``) to include the
    failing task in the message for faster diagnosis.
    """
    try:
        import urllib3
    except ImportError:
        return

    ver_str = getattr(urllib3, "__version__", None)
    if ver_str is None:
        return

    ver_tuple = _parse_version(ver_str)
    if ver_tuple < MIN_URLLIB3_VERSION:
        min_ver_str = ".".join(str(v) for v in MIN_URLLIB3_VERSION)
        msg = _URLLIB3_ROOT_CAUSE.format(ver=ver_str, min_ver=min_ver_str)
        prefix = f"{task_name}: " if task_name else ""
        raise TaskOptionsError(f"{prefix}{msg} {_URLLIB3_FIX}")


def robot_results_dir(base: Path, suite_path: Path) -> Path:
    """Create and return a new results folder for one run of a suite, under ``base``.

    Robot always writes the same file names, so suites sharing a folder replace each other's
    output and a failed step's log is lost to the next step or to a retry. The folder is
    ``<suite>_<YYYYMMDD_HHMMSS>`` in local time, with ``_2``, ``_3``... when that name is taken.
    """
    base.mkdir(parents=True, exist_ok=True)  # apart from the loop, so an unusable base fails at once
    stem = f"{Path(suite_path).stem}_{datetime.now():%Y%m%d_%H%M%S}"
    name, count = stem, 1
    while True:
        try:
            (base / name).mkdir()
            return base / name
        except FileExistsError:
            count += 1
            name = f"{stem}_{count}"


def scratch_org_name(org_config) -> Optional[str]:
    """CumulusCI's name of the org, only when CumulusCI knows it as a scratch org; else None.

    A browser step that is given this name may set a new password there if Salesforce asks for one
    (``scripts/scratch_password.py``)."""
    return (getattr(org_config, "name", None) or None) if getattr(org_config, "scratch", None) else None


def scratch_org_arguments(org_config) -> List[str]:
    """The arguments that give a Robot setup suite ``scratch_org_name``, empty for any other org.

    Always passed: Robot takes a variable that its command line does not set from ``ROBOT_OPTIONS``, which
    could name another org."""
    return ["--variable", f"SCRATCH_ORG:{scratch_org_name(org_config) or ''}"]
