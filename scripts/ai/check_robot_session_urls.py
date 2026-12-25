#!/usr/bin/env python3
"""Fail when a Robot result file contains a Salesforce session URL.

``sf org open --url-only`` prints a frontdoor URL (``secur/frontdoor.jsp?sid=...&otp=...``) that
is a live login. Robot setup suites must never write one into ``output.xml`` or ``log.html``
(``robot/rlm-base/resources/SessionUrlGuard.py``; robot-testing skill, "Session URLs"). This scans
Robot result trees for that material.

``log.html`` stores most strings zlib-compressed and base64-encoded, so a plain text search of it
proves nothing; this decodes them first (each embedded array with ``raw_decode``; an array
that will not decode is itself a finding) and also reads split-log ``.js`` files.

Any browser trace of a signed-in page holds the session: it records the cookies of every request,
also when sign-in happened before tracing started. Trace archives (``.zip``) are searched member by
member; one that cannot be read, or a member over 100 MB, is a finding. Images are searched as
bytes only: text visible in a screenshot is not read. Known limit: a member is read up to the size
the archive declares for it, so one forged to declare less (with a checksum to match) hides its
tail. Browsers do not write such archives; this looks for accidents, not for a disguised leak.

Usage:
    python scripts/ai/check_robot_session_urls.py [PATH ...]

With no PATH it scans ``robot/rlm-base/results`` and the build harness's kept Robot output that
exists: ``.harness/runs/<run>/scenarios/<scenario>/robot_results`` (CLI ``harness.py run``) and
``.harness/tui-runs/<workspace>/robot_results`` (the TUI) (none existing is a pass: a clean checkout has no
results). The Playwright setup scripts (``scripts/setup_ui/``) write to the same folders. Run it on a live run's output directory before declaring a Robot or Playwright change verified.

Exit 0 clean, 1 on a finding (file and kind only; the match is never printed), 2 on bad usage: a
PATH that does not exist, or one that holds no file this reads (nothing was checked).
Stdlib only.
"""
from __future__ import annotations

import base64
import io
import json
import re
import sys
import zipfile
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
# Keep in step with SESSION_URL_PATTERN in scripts/session_url.py (a test compares the two).
SESSION_URL_PATTERN = re.compile(
    r"secur(?:/|%2F|%252F)frontdoor\.jsp"
    r"|(?:[?&;]|%3F|%26|%25(?:3F|26)|\\(?:u00|x)(?:3F|26))(?:sid|otp|cshc)(?:=|%3D|%253D)"
    r"|(?:(?<![0-9A-Za-z_])|(?<=\\[nrt]))(?:sid|otp|cshc)="
    r"|00D[0-9A-Za-z]{12,15}(?:!|%21|%2521)[0-9A-Za-z._]{20,}",
    re.IGNORECASE,
)
# log.html appends string tables with ``window.output["strings"].concat([...])`` (other
# ``.concat(`` calls in its bundled JavaScript are not data); a split log (--splitlog) keeps each
# fragment's strings in ``window.strings<N> = [...]`` in a separate .js file.
_CONCAT = 'window.output["strings"].concat('
_STRINGS_ASSIGN_RE = re.compile(r"window\.strings\d+\s*=\s*")
_SUFFIXES = {".xml", ".html", ".htm", ".txt", ".log", ".json", ".jsonl", ".js",
             ".zip", ".trace", ".network", ".har", ".png", ".jpg", ".jpeg"}
UNDECODABLE = "<undecodable embedded JSON>"
MAX_MEMBER_BYTES = 100 * 1024 * 1024


def _json_text(text: str) -> str:
    """Robot escapes ``<`` and friends as ``\\xNN``, which is not valid JSON."""
    return re.sub(r"\\x([0-9a-fA-F]{2})", r"\\u00\1", text)


def _decode_array(text: str, start: int):
    """Decode the JSON array at ``text[start:]``; ``None`` when it does not decode."""
    try:
        value, _ = json.JSONDecoder().raw_decode(text, start)
    except ValueError:
        return None
    return value if isinstance(value, list) else None


def _decode_entry(entry):
    if not isinstance(entry, str):
        return str(entry)
    if entry.startswith("*"):
        return entry[1:]
    try:
        return zlib.decompress(base64.b64decode(entry)).decode("utf-8", "replace")
    except (ValueError, zlib.error):
        return entry


def _decoded_strings(text: str):
    """Yield every string embedded in a log.html or split-log .js file.

    An embedded array that cannot be decoded is yielded as ``UNDECODABLE`` so the caller reports
    it: an unreadable chunk is never assumed clean.
    """
    text = _json_text(text)  # once, over the whole file
    starts = [m.end() for m in _STRINGS_ASSIGN_RE.finditer(text)]
    pos = text.find(_CONCAT)
    while pos != -1:
        starts.append(pos + len(_CONCAT))
        pos = text.find(_CONCAT, pos + 1)
    for start in starts:
        entries = _decode_array(text, start)
        if entries is None:
            yield UNDECODABLE
            continue
        for entry in entries:
            yield _decode_entry(entry)


def _member(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    with archive.open(info) as member:
        data = member.read(MAX_MEMBER_BYTES + 1)  # the size an archive declares can be wrong
    if len(data) > MAX_MEMBER_BYTES:
        raise ValueError("archive member too large to read")
    return data


def _leaks(name: str, data: bytes) -> bool:
    suffix = Path(name).suffix.lower()
    if suffix == ".zip":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                # By entry, not by name: two members can share a name, and a name finds only the last.
                return any(_leaks(info.filename, _member(archive, info)) for info in archive.infolist())
        except Exception:  # damaged, encrypted, unknown compression, too large: never assumed clean
            return True
    text = data.decode("utf-8", "replace")
    if SESSION_URL_PATTERN.search(text):
        return True
    if suffix not in {".html", ".htm", ".js"}:
        return False
    return any(s == UNDECODABLE or SESSION_URL_PATTERN.search(s) for s in _decoded_strings(text))


def scan_file(path: Path) -> bool:
    """True when ``path`` holds session-URL material (or an embedded chunk that cannot be read)."""
    return _leaks(path.name, path.read_bytes())


def result_files(root) -> list[Path]:
    """The files under ``root`` (or ``root`` itself) that the scan reads."""
    root = Path(root)
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
    return [f for f in files if f.suffix.lower() in _SUFFIXES]


def scan_paths(paths) -> list[Path]:
    return [f for root in paths for f in result_files(root) if scan_file(f)]


# Where the build harness keeps Robot output, relative to .harness/. The CLI harness makes
# runs/<run>/scenarios/<id> (harness.py, harness/scenario_runner.py) and config.py puts
# ROBOT_RESULTS_DIRNAME there; the TUI keeps one per workspace (scripts/build_harness/tui/README.md).
HARNESS_RESULT_GLOBS = ("runs/*/scenarios/*/robot_results", "tui-runs/*/robot_results")


def default_paths(repo: Path = REPO) -> list[Path]:
    candidates = [repo / "robot" / "rlm-base" / "results"]
    for pattern in HARNESS_RESULT_GLOBS:
        candidates += sorted((repo / ".harness").glob(pattern))
    return [p for p in candidates if p.exists()]


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if any(a in ("-h", "--help") for a in args):
        print(__doc__)
        return 0
    paths = [Path(a) for a in args] or default_paths()
    missing = [p for p in paths if not p.exists()]
    if missing:
        print(f"error: not found: {', '.join(map(str, missing))}", file=sys.stderr)
        return 2
    found = {p: result_files(p) for p in paths}
    hits = [f for files in found.values() for f in files if scan_file(f)]
    for hit in hits:
        print(f"SESSION URL in Robot results: {hit}")
    print(f"scanned {len(paths)} results location(s), read {sum(map(len, found.values()))} file(s); "
          f"{len(hits)} file(s) with session URL material")
    # Only for a path the caller named: a clean checkout has an empty default results folder.
    empty = [p for p, files in found.items() if args and not files]
    if empty:
        print(f"error: nothing to scan, so nothing was checked: {', '.join(map(str, empty))}", file=sys.stderr)
    return 1 if hits else 2 if empty else 0


if __name__ == "__main__":
    sys.exit(main())
