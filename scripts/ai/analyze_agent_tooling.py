#!/usr/bin/env python3
"""Analyze the repository's AI-agent tooling surface.

This is the single, tool-agnostic analyzer for the repo's AI-agent layer. It
exposes positional subcommands (mirroring ``scripts/ai/query_erd.py``):

  check     stdlib-only pass/fail gate (default). Safe in a fresh checkout
            before CumulusCI/PyYAML are installed; exits non-zero on failure.
  report    rich Markdown report + JSON scorecard of the tooling surface.
  coverage  Cursor rule / skill coverage matrix and gap analysis.
  all       run check, then report, then coverage.

Design contract:
  * The module imports ONLY the Python standard library at import time, so the
    ``check`` gate runs with no third-party dependencies. The ``check`` gate
    self-verifies this invariant.
  * PyYAML, when installed, is loaded lazily (via importlib, guarded against
    import failure) to parse the skill manifest for ``report``. Without it, a
    line-oriented fallback is used. The fallback recognises skill paths only
    under ``skills/`` and generated sub-files only under
    cci-orchestration, which is all the current manifest declares, so both give
    the same summary today.
  * Written artifacts are deterministic (no embedded wall-clock timestamps) so
    scheduled regeneration only produces a diff on a real change.

Outputs:
  report   -> docs/analysis/tooling-optimization-report.md
              .agents/context/tooling-scorecard.json
  coverage -> .agents/context/rule-skill-coverage.md
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import importlib
import importlib.util
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# Repo-relative path constants (resolved against a repo root computed at runtime)
# ---------------------------------------------------------------------------

REQUIRED_FILES = [
    "AGENTS.md",
    "CLAUDE.md",
    ".github/copilot-instructions.md",
    ".claude/skill-manifest.yml",
    "skills/README.md",
    "scripts/ai/README.md",
]

# Files whose presence the baseline gate asserts, beyond REQUIRED_FILES.
BASELINE_EXTRA_FILES = [
    "scripts/ai/query_erd.py",
    "scripts/ai/generate_cci_reference.py",
    "scripts/ai/skill_manifest.py",
]

MANIFEST_PATH = ".claude/skill-manifest.yml"
AGENTS_PATH = "AGENTS.md"
SKILLS_ROOT = "skills"
RULES_ROOT = ".cursor/rules"
SKILLS_README = "skills/README.md"
AI_README = "scripts/ai/README.md"

REPORT_PATH = "docs/analysis/tooling-optimization-report.md"
SCORECARD_PATH = ".agents/context/tooling-scorecard.json"
COVERAGE_PATH = ".agents/context/rule-skill-coverage.md"

# A backtick-wrapped token that points at a Markdown file, e.g. `foo/bar.md`.
BACKTICK_MD_RE = re.compile(r"`([^`]+\.md)`")
FENCE_RE = re.compile(r"^\s*```")

FULL_CHECK_ENV_HELP = (
    "Full generated-reference checks need PyYAML/CumulusCI, which is not "
    "available (not installed, or failed to import). Activate the "
    "project CCI environment, or install PyYAML with one of: "
    "`pipx runpip cumulusci install PyYAML`, `python -m pip install PyYAML`, or "
    "`python -m pip install cumulusci`."
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def find_repo_root(start: Path | None = None) -> Path:
    """Return the repo root.

    Prefer walking up to a directory that has both AGENTS.md and .git; fall
    back to the script's grandparent (scripts/ai/<file> -> repo root).
    """
    if start is None:
        start = Path(__file__).resolve().parent
    start = start.resolve()
    for candidate in [start, *start.parents]:
        if (candidate / "AGENTS.md").is_file() and (candidate / ".git").exists():
            return candidate
    # Fallback: this file lives at <root>/scripts/ai/analyze_agent_tooling.py.
    here = Path(__file__).resolve()
    if len(here.parents) >= 3:
        return here.parents[2]
    return start


def read_text(path: Path, default: str = "") -> str:
    """Read UTF-8 text, returning ``default`` for missing/unreadable files."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return default


def posix(path: Path) -> str:
    return path.as_posix()


def rel(path: Path, root: Path) -> str:
    """Repo-relative POSIX path when possible, else the absolute POSIX path."""
    try:
        return posix(path.relative_to(root))
    except ValueError:
        return posix(path)


def repo_relative(root: Path, reference: str) -> Path:
    """Resolve a repo-relative reference, neutralizing a stray leading slash.

    ``root / "/abs"`` would discard ``root`` under pathlib semantics, so a
    leading slash is treated as repo-relative rather than filesystem-absolute.
    """
    return root / reference.lstrip("/")


def path_reference_exists(root: Path, reference: str) -> bool:
    if any(ch in reference for ch in "*{}"):
        # Glob/template tokens are matched against the filesystem, not stat'd.
        return bool(list(root.glob(reference.lstrip("/"))))
    return repo_relative(root, reference).is_file()


def strip_fenced_code(text: str) -> str:
    """Remove fenced code blocks so their contents are not parsed as prose."""
    kept: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(line)
    return "\n".join(kept)


def looks_like_concrete_path(token: str) -> bool:
    """True for a token that is a plausible concrete file path.

    Excludes glob/template tokens (``*``, ``**``, ``{version}``) and any token
    containing whitespace.
    """
    if any(ch in token for ch in "*{}"):
        return False
    if any(ch.isspace() for ch in token):
        return False
    return True


#: load_yaml_optional's label when PyYAML imports but can't parse the file.
YAML_PARSE_FAILED = "line-oriented fallback (PyYAML can't parse it)"


def load_yaml_optional(path: Path) -> tuple[dict[str, Any] | None, str]:
    """Load YAML with PyYAML when importable; otherwise return ``(None, label)``.

    ``find_spec`` can report a module that still fails to import (broken or
    partial install), so the actual import is guarded against any import-time
    failure (not only ImportError) and degrades to the line fallback.
    """
    try:
        if importlib.util.find_spec("yaml") is None:
            return None, "line-oriented fallback"
        yaml = importlib.import_module("yaml")
    except Exception:
        return None, "line-oriented fallback"
    try:
        data = yaml.safe_load(read_text(path)) or {}
    except Exception:
        # A parse failure (malformed YAML) also degrades to the line fallback, so
        # report/coverage still write their artifacts; the label tells the checks, which
        # must not trust a partial read of a file PyYAML rejects.
        return None, YAML_PARSE_FAILED
    if not isinstance(data, dict):
        return {}, "PyYAML"
    return data, "PyYAML"


def stdlib_module_names() -> set[str]:
    """Best-effort set of standard-library top-level module names (3.10+)."""
    names = set(getattr(sys, "stdlib_module_names", set()))
    names.update(sys.builtin_module_names)
    # __future__ is stdlib but is sometimes excluded from stdlib_module_names.
    names.add("__future__")
    return names


def top_level_imports(path: Path) -> set[str]:
    """Module-level (import-time) imports only.

    Does NOT descend into function or class bodies, so a lazy in-function
    third-party import (e.g. an ``import yaml`` inside a report/coverage helper)
    is not counted against the stdlib-only-at-import-time contract. Imports in
    module-level ``if``/``try``/``with`` blocks still execute at import time and
    are included.
    """
    tree = ast.parse(read_text(path), filename=str(path))
    imports: set[str] = set()
    scopes = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

    def visit(node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Import):
                for alias in child.names:
                    imports.add(alias.name.split(".", 1)[0])
            elif isinstance(child, ast.ImportFrom) and child.module and child.level == 0:
                imports.add(child.module.split(".", 1)[0])
            elif not isinstance(child, scopes):
                visit(child)

    visit(tree)
    return imports


def sorted_relative_files(root: Path, sub: str, pattern: str) -> list[str]:
    base = root / sub
    if not base.exists():
        return []
    return sorted(
        rel(p, root) for p in base.glob(pattern) if p.is_file()
    )


def first_level_skill_dirs(root: Path) -> set[str]:
    base = root / SKILLS_ROOT
    if not base.is_dir():
        return set()
    return {p.name for p in base.iterdir() if p.is_dir()}


# ---------------------------------------------------------------------------
# Manifest summary (shared by report)
# ---------------------------------------------------------------------------


def parse_manifest_fallback(text: str) -> dict[str, Any]:
    """Conservative line parser for Foundations manifest metadata.

    Top-level scalar metadata is read only from unindented lines, so identical
    keys nested under ``pmos:`` cannot overwrite the Foundations values. Skill
    ids are limited to the ``foundations:`` section so PMOS skill ids do not
    inflate this repo's local count.
    """
    summary: dict[str, Any] = {"skills": [], "skill_paths": [], "auto_generated_subfiles": [],
                               "generated_unreadable": []}

    foundations_text = text
    # A header may carry a trailing comment, and a comment line does not end a section: both
    # are valid YAML, and missing either made the fallback see no skills at all.
    foundations_match = re.search(
        r"(?ms)^foundations:[ \t]*(?:#[^\n]*)?\n(?P<body>.*?)(?=^[^\s#]|\Z)", text)
    if foundations_match:
        foundations_text = foundations_match.group("body")

    # Scope skill extraction to the foundations ``skills:`` block (indent 2),
    # ending at the next sibling key, so ``- id:`` lines under cci_tasks,
    # sfdmu_shapes, grounding, etc. are not miscounted as skills.
    skills_text = ""
    skills_match = re.search(
        r"(?ms)^  skills:[ \t]*(?:#[^\n]*)?\n(?P<body>.*?)(?=^  [^\s#]|\Z)", foundations_text)
    if skills_match:
        skills_text = skills_match.group("body")

    for line in text.splitlines():
        # Top-level scalars only (no leading whitespace).
        if line[:1].isspace():
            continue
        # Not the active release: the manifest is its one home, and a generated snapshot of
        # it is a second copy that goes stale at every cutover until the next regeneration.
        for key in ("manifest_version", "generated_at", "last_verified"):
            prefix = key + ":"
            if line.startswith(prefix):
                summary[key] = line[len(prefix):].strip().strip('"').strip("'")

    # Items count as generated only under an `auto_generated_subfiles:` key. Matching on the
    # path prefix instead took every cci-orchestration file in any list, sub_skills included,
    # so the fallback disagreed with PyYAML as soon as that skill listed an ordinary sub-file.
    # It reads the key in one shape only, the one the manifest writes: a skill's own key
    # (6 spaces in) with a one-line flow list, or with block items 8 spaces in, one scalar
    # per line. Anything else is recorded in `generated_unreadable` rather than read in part,
    # so the checks fail on it instead of guarding only the files they happened to see. That
    # includes every other line naming the key anywhere in the file (a quoted key, a key
    # first in its item, a flow mapping, a list a misread section boundary hid): listing the
    # forms it can't read never ended, so it lists the one it can.
    in_generated = False
    unreadable = summary["generated_unreadable"]
    read_keys: list[str] = []
    for line in skills_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if in_generated:
            if indent == 8 and stripped.startswith("- "):
                item = _fallback_item(stripped[2:])
                if item is None:
                    unreadable.append(stripped)
                else:
                    summary["auto_generated_subfiles"].append(item)
                continue
            if (indent > 6 or line[indent:indent + 1] == "\t"
                    or indent == 6 and stripped.startswith("-")):
                # A continued item, an empty `-`, or an item at another indent (YAML reads
                # `- x` at the key's own indent as an item too)
                unreadable.append(stripped)
                continue
            in_generated = False
        if stripped.startswith("- id:"):
            in_generated = False
            summary["skills"].append(_fallback_scalar(stripped.split(":", 1)[1]))
        elif not stripped.startswith("- "):
            key, _, rest = stripped.partition(":")
            if key == "auto_generated_subfiles" and indent == 6:
                read_keys.append(stripped)
                inline = rest.strip()
                if inline.startswith("["):
                    # A flow list (`[a.md, "b.md"]`) is valid YAML too; skipping it would let a
                    # missing generated file pass every check without PyYAML.
                    items = _fallback_flow_list(inline)
                    if items is None:
                        unreadable.append(stripped)
                    else:
                        summary["auto_generated_subfiles"].extend(items)
                elif not inline or inline.startswith("#"):
                    in_generated = True
                else:
                    unreadable.append(stripped)
            if stripped.startswith("path:"):
                value = _fallback_scalar(stripped.split(":", 1)[1])
                if value.startswith("skills/"):
                    summary["skill_paths"].append(value)
    # Only an escape spells a key without its own text (`"auto\x5Fgenerated…"`, a quoted key
    # continued after a `\`); an alias or merge key repeats a key already written out. The
    # manifest has no backslash, so without PyYAML one on any line fails the checks.
    unreadable.extend(line.strip() for line in text.splitlines()
                      if "\\" in line and not line.strip().startswith("#"))
    for line in text.splitlines():
        stripped = line.strip()
        if "auto_generated_subfiles" in stripped and not stripped.startswith("#"):
            if stripped in read_keys:
                read_keys.remove(stripped)
            else:
                unreadable.append(stripped)
    return summary


#: A generated item the no-PyYAML reader accepts: a plain path, bare or wholly quoted, so it
#: reads the same in both parsers. Anything else (escapes, an embedded quote or `#`, a
#: space, a value YAML reads as a list, mapping or alias) is refused rather than decoded.
_PLAIN_PATH_ITEM = re.compile(r"""(["']?)([A-Za-z0-9._/][A-Za-z0-9._/-]*)\1""")


def _fallback_item(raw: str) -> str | None:
    """A block list item's path, or None when it isn't one plain path (with an optional
    trailing ` # comment`)."""
    value = re.sub(r"\s+#.*\Z", "", raw.strip())
    match = _PLAIN_PATH_ITEM.fullmatch(value)
    return match.group(2) if match else None


def _fallback_flow_list(raw: str) -> list[str] | None:
    """The paths of a one-line flow list such as `["a.md", b.md]  # note`, or None unless
    it closes on its line and every item is a plain path (so a ` #` inside the brackets,
    which starts a comment the list may go on past, is refused too)."""
    match = re.fullmatch(r"\[([^\[\]{}]*)\](?:\s+#.*)?\s*", raw)
    if not match:
        return None
    parts = [part.strip() for part in match.group(1).split(",")]
    if parts[-1] == "":  # `[]` and a trailing comma (`[a, ]`) are valid YAML
        parts.pop()
    items = [_PLAIN_PATH_ITEM.fullmatch(part) for part in parts]
    if not all(items):
        return None
    return [item.group(2) for item in items]


def _fallback_scalar(raw: str) -> str:
    """A one-line YAML scalar as PyYAML reads it, for the values the fallback collects.

    Quotes are removed (a quoted path is the same path) and a trailing comment dropped, so
    `- ".cursor/x.md"  # note` and `- .cursor/x.md` both give `.cursor/x.md`. Escapes inside
    double quotes are undone for the backslash and the double quote, all a path can need.
    """
    value = raw.strip()
    if value and value[0] in "\"'":
        quote, out, i = value[0], [], 1
        while i < len(value):
            char = value[i]
            if quote == "'" and char == "'" and value[i + 1:i + 2] == "'":
                out.append("'")
                i += 2
                continue
            if char == quote:
                break
            if quote == '"' and char == "\\" and i + 1 < len(value):
                i += 1
                char = value[i]
            out.append(char)
            i += 1
        return "".join(out)
    return re.split(r"\s#", value, maxsplit=1)[0].strip()


def _version_str(value: Any) -> Any:
    """Render a version-like scalar as a string so PyYAML (int 2) and the
    line fallback (str '2') produce identical, environment-independent output."""
    return None if value is None else str(value)


def summarize_manifest(root: Path) -> dict[str, Any]:
    """Summarize the skill manifest.

    The output is environment-independent: the PyYAML and line-fallback paths
    produce the same data, and no ``parser`` label is recorded, so a committed
    artifact does not drift just because PyYAML is (or is not) installed.
    """
    manifest = root / MANIFEST_PATH
    if not manifest.is_file():
        return {"present": False}

    data, _parser = load_yaml_optional(manifest)
    if data is not None:
        foundations = data.get("foundations") or {}
        if not isinstance(foundations, dict):
            foundations = {}
        skills = foundations.get("skills") or []
        if not isinstance(skills, list):
            skills = []
        skill_ids = [s.get("id") for s in skills if isinstance(s, dict) and s.get("id")]
        skill_paths = [s.get("path") for s in skills if isinstance(s, dict) and s.get("path")]
        generated_subfiles: list[str] = []
        for s in skills:
            if isinstance(s, dict):
                generated_subfiles.extend(s.get("auto_generated_subfiles") or [])
        return {
            "present": True,
            "manifest_version": _version_str(data.get("manifest_version")),
            "generated_at": _scalar(data.get("generated_at")),
            "last_verified": _scalar(data.get("last_verified")),
            "skill_count": len(skill_ids),
            "skill_ids": sorted(str(s) for s in skill_ids),
            "skill_paths": sorted(str(p) for p in skill_paths),
            "auto_generated_subfiles": sorted(str(p) for p in generated_subfiles),
        }

    fb = parse_manifest_fallback(read_text(manifest))
    return {
        "present": True,
        "manifest_version": _version_str(fb.get("manifest_version")),
        "generated_at": fb.get("generated_at"),
        "last_verified": fb.get("last_verified"),
        "skill_count": len(fb.get("skills", [])),
        "skill_ids": sorted(fb.get("skills", [])),
        "skill_paths": sorted(fb.get("skill_paths", [])),
        "auto_generated_subfiles": sorted(fb.get("auto_generated_subfiles", [])),
    }


def _scalar(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


# ===========================================================================
# Subcommand: check  (stdlib-only pass/fail gate)
# ===========================================================================


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str
    skipped: bool = False


#: The banner a generated file carries: "Auto-generated by scripts/...py", with the
#: markdown the CCI references use (`> **Auto-generated** by `scripts/ai/x.py``) allowed.
#: The path must end at `.py`: a name that runs on (`.pyc`, `.py.bak`, `.py-old`) is not
#: read as the script it starts with. A sentence-ending period is allowed.
_GENERATOR_MARKER = re.compile(
    r"Auto-generated\**\s+by\s+`?(scripts/[\w./-]+?\.py)(?![\w/-]|\.[\w/-])`?")


def generated_reference_files(root: Path) -> list[str]:
    """The generated files the manifest declares, under each skill's `auto_generated_subfiles`.

    This used to be a hardcoded list of the three CCI references. A generator that moved
    or renamed its outputs would then have made these checks false-fail, or, with the list
    edited to match, stop guarding whatever was not listed. The manifest already declares
    the files, so it is the one list to keep.
    """
    return list(summarize_manifest(root).get("auto_generated_subfiles") or [])


def generated_unreadable(root: Path) -> list[str]:
    """Why the manifest's `auto_generated_subfiles` lists can't be read whole: with PyYAML,
    a skill whose value isn't a list of paths, or the manifest itself when PyYAML rejects it;
    without, each line the line reader can't read."""
    manifest = root / MANIFEST_PATH
    if not manifest.is_file():
        return []
    data, label = load_yaml_optional(manifest)
    if data is not None:
        foundations = data.get("foundations")
        skills = foundations.get("skills") if isinstance(foundations, dict) else None
        for skill in skills if isinstance(skills, list) else []:
            listed = skill.get("auto_generated_subfiles") if isinstance(skill, dict) else None
            if listed is not None and not (isinstance(listed, list)
                                           and all(isinstance(x, str) for x in listed)):
                return [f"skill {skill.get('id')!r} declares {listed!r}, not a list of paths"]
        return []
    if label == YAML_PARSE_FAILED:
        return ["PyYAML can't parse the manifest; fix its syntax"]
    return [f"without PyYAML, the line reader can't read {line!r} whole (it reads "
            "auto_generated_subfiles only as a skill's own key with a one-line list or one plain "
            "path per line, and refuses a backslash anywhere in the manifest); write it that way, "
            "or install PyYAML"
            for line in parse_manifest_fallback(read_text(manifest))["generated_unreadable"]]


def _unreadable_detail(lines: list[str]) -> str:
    return f"{MANIFEST_PATH}: auto_generated_subfiles can't be read whole: {lines[0]}"


def check_required_files(root: Path) -> CheckResult:
    unreadable = generated_unreadable(root)
    if unreadable:
        return CheckResult("required files", False, _unreadable_detail(unreadable))
    targets = REQUIRED_FILES + BASELINE_EXTRA_FILES + generated_reference_files(root)
    missing = [t for t in targets if not (root / t).is_file()]
    if missing:
        return CheckResult("required files", False, "missing: " + ", ".join(sorted(missing)))
    return CheckResult("required files", True, f"found {len(targets)} baseline files")


def check_python_syntax(root: Path) -> CheckResult:
    ai_dir = root / "scripts" / "ai"
    failures: list[str] = []
    for path in sorted(ai_dir.glob("*.py")):
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            failures.append(f"{rel(path, root)}:{exc.lineno}: {exc.msg}")
        except (OSError, UnicodeDecodeError) as exc:
            failures.append(f"{rel(path, root)}: unreadable ({exc.__class__.__name__})")
    if failures:
        return CheckResult("python syntax", False, "; ".join(failures))
    return CheckResult("python syntax", True, "all scripts/ai/*.py parse with ast")


def check_baseline_imports(root: Path) -> CheckResult:
    path = root / "scripts" / "ai" / "analyze_agent_tooling.py"
    if not path.is_file():
        return CheckResult("baseline imports", False, f"missing {rel(path, root)}")
    try:
        imports = top_level_imports(path)
    except (SyntaxError, OSError, UnicodeDecodeError) as exc:
        return CheckResult("baseline imports", False, f"could not parse imports: {exc}")
    # `sys.stdlib_module_names` is 3.10+. Without it the known-stdlib set collapses
    # to the builtins, every stdlib import looks external, and the check fails
    # naming `json, os, re, …` as non-stdlib — a finding that sends the reader
    # chasing nothing. Say which interpreter is wrong instead. The repo's floor is
    # 3.10 anyway (scripts/ai/README.md) and CI runs 3.13, so this only fires when
    # someone reaches for an older `python3` by hand.
    if not hasattr(sys, "stdlib_module_names"):
        return CheckResult(
            "baseline imports", False,
            "cannot evaluate on Python "
            f"{sys.version_info.major}.{sys.version_info.minor}: needs "
            "sys.stdlib_module_names (3.10+). Re-run with a 3.10+ interpreter — "
            "this says nothing about the imports themselves",
        )
    external = sorted(imports - stdlib_module_names())
    if external:
        return CheckResult(
            "baseline imports", False,
            f"analyze_agent_tooling.py imports non-stdlib modules: {', '.join(external)}",
        )
    return CheckResult("baseline imports", True, "analyze_agent_tooling.py uses stdlib imports only")


def check_optional_dependency_messages(root: Path) -> CheckResult:
    expected = {
        "scripts/ai/generate_cci_reference.py": ["PyYAML"],
        "scripts/ai/skill_manifest.py": ["PyYAML", "minimal fallback"],
    }
    missing: list[str] = []
    for rel_path, needles in expected.items():
        path = root / rel_path
        if not path.is_file():
            missing.append(f"{rel_path} missing")
            continue
        text = read_text(path)
        for needle in needles:
            if needle not in text:
                missing.append(f"{rel_path} missing {needle!r}")
    if missing:
        return CheckResult("dependency guidance", False, "; ".join(missing))
    return CheckResult("dependency guidance", True, "PyYAML/CCI activation guidance is present")


def check_manifest_high_level_keys(root: Path) -> CheckResult:
    manifest = root / MANIFEST_PATH
    if not manifest.is_file():
        return CheckResult("manifest baseline", False, f"missing {MANIFEST_PATH}")
    text = read_text(manifest)
    required = ("manifest_version:", "foundations:", "pmos:", "skills:", "grounding:")
    missing = [k for k in required if k not in text]
    if missing:
        return CheckResult("manifest baseline", False, "missing high-level keys: " + ", ".join(missing))
    return CheckResult("manifest baseline", True, "manifest has required high-level keys")


def check_generated_reference_presence(root: Path) -> CheckResult:
    unreadable = generated_unreadable(root)
    if unreadable:
        return CheckResult("generated reference markers", False, _unreadable_detail(unreadable))
    files = generated_reference_files(root)
    if not files:
        # An empty list would pass every loop below; the manifest has always declared some.
        return CheckResult("generated reference markers", False,
                           f"{MANIFEST_PATH} declares no auto_generated_subfiles")
    absent: list[str] = []
    unmarked: list[str] = []
    for rel_path in files:
        path = root / rel_path
        if not path.is_file():
            absent.append(rel_path)
            continue
        text = read_text(path)
        # The generator is the script the "Auto-generated ... by" line names, not any script
        # the file mentions: a reference lists commands, so a body example must not stand in
        # for a broken banner.
        declared = _GENERATOR_MARKER.search(text)
        if not declared or not (root / declared.group(1)).is_file():
            unmarked.append(rel_path)
    if absent or unmarked:
        parts = []
        if absent:
            parts.append("absent: " + ", ".join(absent))
        if unmarked:
            parts.append("missing generator marker: " + ", ".join(unmarked))
        return CheckResult("generated reference markers", False, "; ".join(parts))
    return CheckResult("generated reference markers", True,
                       f"{len(files)} generated files the manifest declares name their generator")


def check_readme_explains_check_modes(root: Path) -> CheckResult:
    path = root / AI_README
    if not path.is_file():
        return CheckResult("README check modes", False, f"missing {AI_README}")
    text = read_text(path).lower()
    # Accept singular or plural ("check" / "checks") to avoid brittle matching.
    patterns = {
        "baseline static check": r"baseline static checks?",
        "full generated-reference check": r"full generated-reference checks?",
    }
    missing = [label for label, pat in patterns.items() if not re.search(pat, text)]
    if missing:
        return CheckResult("README check modes", False, "missing phrases: " + ", ".join(missing))
    return CheckResult("README check modes", True, "README documents baseline vs full check modes")


def _owning_skill_dir(sub: Path, skills_root: Path) -> Path | None:
    """Nearest ancestor directory holding a ``SKILL.md``, or None if there is none."""
    for candidate in sub.parents:
        if (candidate / "SKILL.md").is_file():
            return candidate
        if candidate == skills_root:
            break
    return None


def _referenced_md_tokens(parent_text: str) -> set[str]:
    """``.md`` path tokens a parent registers, from code spans and link targets.

    Only these two forms count: a passing mention in prose is not a registry
    entry. Code spans are split on whitespace so a command like
    ``python tools/x.py note.md`` yields its individual tokens.
    """
    out: set[str] = set()
    for m in re.finditer(r"`([^`\n]+)`", parent_text):
        out.update(m.group(1).split())
    for m in re.finditer(r"]\(([^)\s\n]+)", parent_text):
        out.add(m.group(1))
    return {
        t for t in (raw.split("#", 1)[0].strip("<>()[],;:\"'") for raw in out)
        if t.endswith(".md") or (t.endswith("*.md") or "*" in t and ".md" in t)
    }


def _names_subfile(parent_text: str, sub: Path, skill_dir: Path, root: Path) -> bool:
    """Does the parent actually register this sub-file?

    Substring matching is wrong in both directions, and all three cases are
    reproducible in this repo:

    - ``data-model.md`` occurs inside ``authoring-and-data-model.md``, so an
      unregistered file passes on a longer sibling's name;
    - a bounded name still matches *another* skill's identically-named sub-file,
      because a path separator satisfies any word boundary — so a reference to
      ``skills/other/note.md`` would register your own ``note.md``;
    - and a mention in prose is not registration.

    So resolve each referenced token to a real path and compare it to this
    sub-file. Three bases are tried because all three are in live use: relative
    to the skill directory (``references/domains/usage.md``), relative to the skills root
    (``troubleshooting/references/large-deal-preprocess-reference.md``), and repo-relative
    (``skills/...``). Globs (``references/domains/*.md``) are matched against the
    relative path, since that is how whole sub-directories get registered.
    """
    skills_root = root / SKILLS_ROOT
    rels = (str(sub.relative_to(skill_dir)), str(sub.relative_to(skills_root)), str(sub.relative_to(root)))
    for tok in _referenced_md_tokens(parent_text):
        if "*" in tok:
            if any(fnmatch.fnmatch(r, tok) for r in rels):
                return True
            continue
        for base in (skill_dir, skills_root, root):
            try:
                if (base / tok).resolve() == sub.resolve():
                    return True
            except (OSError, ValueError):
                continue
    return False


def check_skill_subfile_registration(root: Path) -> CheckResult:
    """Each skill sub-file must be named by its own parent ``SKILL.md``.

    The parent is the only registry — ``AGENTS.md`` deliberately carries no
    second-level index — so a sub-file its parent omits is unreachable from
    every documented entry point. This check exists because that used to be
    caught incidentally by the AGENTS.md sub-file table.
    """
    skills_root = root / SKILLS_ROOT
    if not skills_root.is_dir():
        return CheckResult("skill sub-file registration", False, f"missing {SKILLS_ROOT}")

    unregistered: list[str] = []
    orphaned: list[str] = []
    checked = 0
    # Enumerate sub-files first, then resolve each one's parent. Iterating
    # parents instead would visit only directories that already contain a
    # SKILL.md, so a sub-file with no parent at all -- the least reachable case
    # there is -- would never be looked at and the gate would pass.
    for sub in sorted(p for p in skills_root.rglob("*.md") if p.name != "SKILL.md"):
        if sub.parent == skills_root:
            continue  # skills/README.md and friends are the root index, not sub-files
        skill_dir = _owning_skill_dir(sub, skills_root)
        if skill_dir is None:
            orphaned.append(rel(sub, root))
            continue
        checked += 1
        if not _names_subfile(read_text(skill_dir / "SKILL.md"), sub, skill_dir, root):
            unregistered.append(rel(sub, root))

    if orphaned or unregistered:
        parts = []
        if orphaned:
            parts.append(
                f"{len(orphaned)} sub-file(s) have no ancestor SKILL.md at all: "
                + ", ".join(orphaned)
            )
        if unregistered:
            parts.append(
                f"{len(unregistered)} sub-file(s) not registered by their parent SKILL.md, so they "
                "are unreachable from any entry point (register as a code span or Markdown link, "
                "e.g. `sub-file.md` — a bare mention in prose does not count): "
                + ", ".join(unregistered)
            )
        return CheckResult("skill sub-file registration", False, "; ".join(parts))
    return CheckResult(
        "skill sub-file registration",
        True,
        f"all {checked} skill sub-files are registered by their parent SKILL.md",
    )


def rule_table_readable(root: Path) -> tuple[bool, str]:
    """Can the File-Specific Rules table actually be *read*, not merely located?

    Returns (ok, detail). Callers use this instead of testing for the heading,
    because the two failures are different: a missing heading is loud, whereas
    "heading kept as a pointer, table moved elsewhere" parses to zero rows and
    silently renders every rule as unlisted.

    Rows are compared to the ``.mdc`` inventory **by name, not by count**. A count
    was the original check and it is a proxy: rename a rule, or add one while a row
    for a deleted rule lingers, and ``len(rows) == len(mdc)`` holds while the new
    rule has no mapping at all. Skill targets are also resolved on disk, because
    ``normalize_equivalent_skill`` synthesizes ``skills/<ref>`` from any
    backticked ``.md`` token without checking it exists -- so a typo like
    ``SKIL.md`` otherwise reads as a satisfied mapping.
    """
    text = read_text(root / SKILLS_README)
    if file_specific_rules_region(text) is None:
        return False, f"No 'File-Specific Rules' heading found in {SKILLS_README}."
    rows = parse_rule_table(text)
    mdc = sorted_relative_files(root, RULES_ROOT, "*.mdc")
    names = {Path(p).name for p in mdc}
    if not rows:
        return False, (
            f"The 'File-Specific Rules' heading in {SKILLS_README} exists but no "
            f"table rows parsed under it, while {len(mdc)} .mdc rule file(s) exist "
            "— the table has probably moved and left the heading behind."
        )
    problems: list[str] = []
    unlisted = sorted(names - rows.keys())
    if unlisted:
        problems.append(
            f"{len(unlisted)} .mdc rule file(s) have no row in {SKILLS_README}, so "
            f"coverage would under-report: {', '.join(unlisted)}"
        )
    stale = sorted(rows.keys() - names)
    if stale:
        problems.append(
            f"{len(stale)} row(s) in {SKILLS_README} name a .mdc file that does not "
            f"exist: {', '.join(stale)}"
        )
    # parse_rule_table keeps the cell's own path for display, which is normally
    # relative to skills/ ("cci-orchestration/SKILL.md") but may be written
    # repo-root-relative. Accept either, the same way normalize_equivalent_skill does.
    def resolves(ref: str) -> bool:
        return (root / SKILLS_ROOT / ref).exists() or (root / ref).exists()

    broken = sorted({
        row["skill"] for row in rows.values()
        if row.get("skill") and not resolves(row["skill"])
    })
    if broken:
        problems.append(
            f"{len(broken)} row(s) point at a skill file that does not exist: "
            + ", ".join(broken)
        )
    # A row present but saying nothing is the quietest failure of the three: the
    # name matches, so the set comparison is happy, and the skill path is empty, so
    # the existence test skips it. `check` passed and the matrix rendered the rule
    # as listed with no mapping. A row must resolve to a skill or explicitly claim
    # stand-alone; "blank" is not a third option.
    empty = sorted(
        name for name, row in rows.items()
        if not row.get("skill") and not row.get("standalone")
    )
    if empty:
        problems.append(
            f"{len(empty)} row(s) name neither a skill file nor an explicit "
            f"stand-alone note: {', '.join(empty)}"
        )
    if problems:
        return False, " ".join(problems)
    return True, f"{len(rows)} rule row(s) matched against {len(mdc)} .mdc file(s), all skill targets resolve"


def check_rule_table_readable(root: Path) -> CheckResult:
    """Fail at PR time, not only in the scheduled report.

    The ``check`` gate is the only leg that runs on a pull request, so a
    rule-table break was previously invisible until the scheduled drift job --
    which then committed the wrong artifact rather than failing.
    """
    ok, detail = rule_table_readable(root)
    return CheckResult("rule table readable", ok, detail)


def check_rule_owners(root: Path) -> CheckResult:
    """Fail when a skill-mapped rule's owner could not be inferred.

    Also fails on a rule file that isn't valid UTF-8: ``read_text`` turns it
    into an empty string, so it would otherwise be collected with no globs or
    safeguards and pass every check silently.
    """
    unreadable = []
    for rule_path in sorted((root / RULES_ROOT).glob("*.mdc")):
        try:
            rule_path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            unreadable.append(f"{rel(rule_path, root)} ({exc.__class__.__name__})")
    if unreadable:
        return CheckResult("rule owners", False, "unreadable rule file(s): " + "; ".join(unreadable))
    try:
        rules = collect_rules(root)
    except Exception as exc:
        # Fail, not skip: the rule-table check only inventories filenames and the
        # README, so an unreadable .mdc would otherwise pass with no owner checked.
        return CheckResult("rule owners", False, f"could not collect rules: {exc}")
    unmapped = [f"{r.name} -> {r.equivalent_skill}" for r in rules if r.owner == UNMAPPED_OWNER]
    if unmapped:
        return CheckResult("rule owners", False,
                           "no OWNER_KEYWORDS entry for: " + "; ".join(unmapped))
    # A keyword can also match the wrong owner (a generic one shadowing a specific
    # one), which the unmapped test can't see. The recommended rules declare their
    # owner, so check inference agrees with every declaration.
    mismatched = []
    for rec in RECOMMENDED_SKILL_RULES:
        inferred = infer_owner(rec.suggested_rule, rec.skill_path)
        if inferred != rec.owner:
            mismatched.append(f"{rec.suggested_rule} -> {inferred} (declared {rec.owner})")
    if mismatched:
        return CheckResult("rule owners", False,
                           "OWNER_KEYWORDS infers the wrong owner for: " + "; ".join(mismatched))
    defaulted = sum(1 for r in rules if not r.equivalent_skill and r.owner == DEFAULT_OWNER)
    return CheckResult("rule owners", True,
                       f"{len(rules)} rule owners assigned: {len(rules) - defaulted} inferred, "
                       f"{defaulted} stand-alone defaulted to {DEFAULT_OWNER}")


# Launch checks deliberately share the existing stdlib-only baseline entry point.
AGENTS_MAX_BYTES = 25_000
NAVIGATION_ROOTS = (
    "README.md", "AGENTS.md", ".agents/README.md",
    ".github/copilot-instructions.md", "docs/guides/agent-skill-discovery.md",
    "docs/index.md", "docs/guides/workshop/README.md",
)


def _skill_dirs(root: Path) -> list[Path]:
    return sorted(p for p in (root / SKILLS_ROOT).glob("*") if p.is_dir())


def _discovery_scalar(frontmatter: str, key: str) -> str:
    """Read the repo's portable YAML scalar subset, not arbitrary YAML.

    Required discovery fields use plain/quoted one-line strings or folded/literal
    blocks. Reject ambiguous YAML types and duplicate keys rather than guessing.
    Other frontmatter fields are outside this check's scope.
    """
    lines = frontmatter.splitlines()
    hits = []
    # Compare decoded keys so spacing and quoting cannot hide a duplicate.
    field = re.compile(r'''("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^ \t:#][^:]*?)[ \t]*:(?:[ \t]+(.*)|$)''')
    for i, line in enumerate(lines):
        if re.match(r"[?:](?:[ \t]|$)", line):
            raise ValueError(f"{key}: explicit mapping keys are outside the portable subset")
        match = field.fullmatch(line)
        if not match:
            continue
        label = match[1].rstrip(" \t")
        if label.startswith(("!", "&", "*", "[", "{")):
            raise ValueError(f"{key}: use plain or quoted string keys")
        if label.startswith('"'):
            try:
                label = json.loads(label)
            except ValueError as exc:
                raise ValueError(f"{key}: use JSON-compatible quoted keys") from exc
        elif label.startswith("'"):
            label = label[1:-1].replace("''", "'")
        if label == key:
            hits.append((i, match[2] or ""))
    if len(hits) != 1:
        raise ValueError(f"{key}: expected one top-level field")
    index, value = hits[0]
    if value in (">", ">-", ">+", "|", "|-", "|+"):
        block = []
        for line in lines[index + 1:]:
            if line and not line.startswith(" "):
                break
            block.append(line)
        nonblank = [line for line in block if line.strip()]
        if not nonblank:
            return ""
        indent = len(nonblank[0]) - len(nonblank[0].lstrip(" "))
        if any(len(line) - len(line.lstrip(" ")) < indent for line in nonblank):
            raise ValueError(f"{key}: inconsistent block indentation")
        parts = [line[indent:] for line in block]
        trailing = 0
        while parts and not parts[-1]:
            parts.pop()
            trailing += 1
        # Keep the portable folded subset to a single, uniformly indented paragraph;
        # literal blocks support paragraph breaks without needing a full YAML parser.
        if value.startswith(">") and any(not line or line.startswith((" ", "\t")) for line in parts):
            raise ValueError(f"{key}: use a literal block for paragraphs or extra indentation")
        rendered = (" " if value.startswith(">") else "\n").join(parts)
        ending = "" if value.endswith("-") else "\n" * (trailing + 1 if value.endswith("+") else 1)
        return rendered + ending
    following = lines[index + 1:]
    first_content = next((line for line in following if line.strip()), "")
    if first_content.startswith((" ", "\t")):
        raise ValueError(f"{key}: use a folded/literal block for multiline text")
    if value.startswith('"'):
        try:
            parsed = json.loads(value)
        except ValueError as exc:
            raise ValueError(f"{key}: use a JSON-compatible quoted string or a block scalar") from exc
        if not isinstance(parsed, str):
            raise ValueError(f"{key}: expected a string")
        return parsed
    if value.startswith("'"):
        if not re.fullmatch(r"'(?:[^']|'')*'", value):
            raise ValueError(f"{key}: malformed single-quoted string")
        return value[1:-1].replace("''", "'")
    value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
    # YAML plain scalars cannot start with reserved indicators. The three
    # context-sensitive indicators (- ? :) remain legal before non-whitespace.
    # YAML 1.1 readers also infer timestamps; quote them for portable strings.
    timestamp = (r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}(?:[Tt]|[ \t]+)"
                 r"[0-9]{1,2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]*)?"
                 r"(?:[ \t]*(?:Z|[-+][0-9]{1,2}(?::[0-9]{2})?))?")
    if (not value or value[0] in "#,[]{}&*!|>%@`"
            or re.match(r"[-?:](?:\s|$)", value)
            or re.search(r":(?:\s|$)", value)
            or re.fullmatch(timestamp, value)
            or value.lower() in {"null", "~", "true", "false", "yes", "no", "y", "n", "on", "off", ".nan", ".inf", "-.inf", "+.inf"}
            or re.fullmatch(r"[-+]?(?:\d[\d.eE+_:/-]*|0[xX][0-9a-fA-F_]+|0[oO][0-7_]+|0[bB][01_]+|\.\d+(?:[eE][-+]?\d+)?)", value)):
        raise ValueError(f"{key}: use a string (plain, quoted, or block scalar)")
    return value


def check_skill_discovery_metadata(root: Path) -> CheckResult:
    failures = []
    dirs = _skill_dirs(root)
    for directory in dirs:
        path = directory / "SKILL.md"
        try:
            fm = extract_frontmatter(path.read_text(encoding="utf-8"))
            name = _discovery_scalar(fm, "name")
            description = _discovery_scalar(fm, "description")
            if (name != directory.name or not 1 <= len(name) <= 64
                    or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name)):
                raise ValueError("name must match its directory and use 1–64 lowercase letters/digits/hyphens")
            if not description.strip() or len(description) > 1024:
                raise ValueError("description must be a non-empty string of at most 1,024 characters")
        except (OSError, UnicodeError, ValueError) as exc:
            failures.append(f"{rel(path, root)}: {exc}")
    return CheckResult("skill discovery metadata", bool(dirs) and not failures,
                       "; ".join(failures) if failures else f"{len(dirs)} skills checked" if dirs else "no skills found")


def check_instruction_budget(root: Path) -> CheckResult:
    path = root / AGENTS_PATH
    try:
        size = len(path.read_bytes())
    except OSError as exc:
        return CheckResult("root instruction budget", False, str(exc))
    return CheckResult("root instruction budget", 0 < size <= AGENTS_MAX_BYTES,
                       f"{AGENTS_PATH}: {size:,} bytes; repository ceiling {AGENTS_MAX_BYTES:,} (not a client context limit)")


AGENTS_INDEX_HEADING = "## AI Agent Skill Index"
AGENTS_INDEX_HEADING_RE = re.compile(r"^## AI Agent Skill Index[ \t]*$", re.MULTILINE)
SKILL_ROUTER_PATH = f"{SKILLS_ROOT}/README.md"
LIST_ITEM_RE = re.compile(r"[ \t]*[-*+][ \t]")


def markdown_section(text: str, heading_re: re.Pattern) -> str | None:
    """The body under the heading heading_re matches, up to the next heading of any level.

    Fenced code is stripped first, so a heading or listing inside a fence never counts.
    None when the heading is missing.
    """
    text = strip_fenced_code(text)
    heading = heading_re.search(text)
    if heading is None:
        return None
    body = text[heading.end():]
    next_heading = re.search(r"^#{1,6}\s", body, re.MULTILINE)
    return body[:next_heading.start()] if next_heading else body


def agents_index_tokens(agents_text: str) -> list[str] | None:
    """Code spans in the AGENTS.md index list, or None when the section is missing.

    The index is a compact list of code spans: a bare skill name (`pricing-setup`), a
    path under a skill (`cci-orchestration/references/custom-task-authoring.md`) or another repo
    path (`docker/README.md`). Only list items, with the indented lines they wrap onto,
    before the next heading of any level are read, so a name that appears only in prose
    or in a following subsection is not listed.
    """
    section = markdown_section(agents_text, AGENTS_INDEX_HEADING_RE)
    if section is None:
        return None
    items, in_item = [], False
    for line in section.splitlines():
        if LIST_ITEM_RE.match(line):
            in_item = True
        elif not (in_item and line[:1] in (" ", "\t") and line.strip()):
            in_item = False
            continue
        items.append(line)
    return [token.strip() for token in re.findall(r"`([^`\n]+)`", "\n".join(items))]


SKILL_ROUTER_HEADING_RE = re.compile(r"^## Skill Router[ \t]*$", re.MULTILINE)


def router_skill_names(router_text: str) -> set[str]:
    """Skills linked as `<name>/SKILL.md` in the README's `## Skill Router` section.

    Links elsewhere in the README (prose, the File-Specific Rules table) and in fenced
    code do not count, so deleting a skill's router row cannot pass on a stray link.
    """
    text = strip_fenced_code(router_text)
    heading = SKILL_ROUTER_HEADING_RE.search(text)
    if heading is None:
        return set()
    body = text[heading.end():]
    next_heading = re.search(r"^## ", body, re.MULTILINE)
    section = body[:next_heading.start()] if next_heading else body
    return set(re.findall(r"\]\(([a-z0-9][a-z0-9-]*)/SKILL\.md\)", section))


def check_skill_index_parity(root: Path) -> CheckResult:
    """The AGENTS.md index and the router each cover every skill, and the index names nothing stale.

    AGENTS.md carries only names; the router carries the "I need to..." intent. Each is
    useless for discovery if it silently drops a skill, and a renamed or deleted skill
    left in the index sends agents to a file that does not exist.
    """
    expected = {p.name for p in _skill_dirs(root) if (p / "SKILL.md").is_file()}
    try:
        tokens = agents_index_tokens((root / AGENTS_PATH).read_text(encoding="utf-8"))
        router_names = router_skill_names((root / SKILL_ROUTER_PATH).read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as exc:
        return CheckResult("skill index parity", False, str(exc))
    failures = []
    if tokens is None:
        failures.append(f"{AGENTS_PATH}: no '{AGENTS_INDEX_HEADING}' section")
    else:
        listed, unknown = set(), set()
        for token in tokens:
            rel = token[len(SKILLS_ROOT) + 1:] if token.startswith(f"{SKILLS_ROOT}/") else token
            first = rel.split("/", 1)[0]
            if "/" not in rel and rel in expected:
                listed.add(rel)
            elif "/" in rel and first in expected and (root / SKILLS_ROOT / rel).exists():
                listed.add(first)
            elif first in expected or not (root / token).exists():
                unknown.add(token)
        if expected - listed:
            failures.append(f"{AGENTS_PATH} index is missing {sorted(expected - listed)}")
        if unknown:
            failures.append(f"{AGENTS_PATH} index names unknown skills or missing paths {sorted(unknown)}")
    if expected - router_names:
        failures.append(f"{SKILL_ROUTER_PATH} router is missing {sorted(expected - router_names)}")
    return CheckResult("skill index parity", bool(expected) and not failures,
                       "; ".join(failures) if failures
                       else f"{len(expected)} skills listed in the AGENTS.md index and linked from the router"
                       if expected else "no skills found")


SCRIPT_REFERENCE_HEADING_RE = re.compile(r"^## Script Reference[ \t]*$", re.MULTILINE)
# scripts/<dir>/ folders with a tracked README.md that need no Script Reference row, each with
# the reason. Empty today; add an entry here rather than weakening the check.
SCRIPT_REFERENCE_EXEMPT: dict[str, str] = {}


def script_reference_tokens(router_text: str) -> list[str] | None:
    """Code spans in the skills/README.md Script Reference table rows, or None when the section is missing.

    Only table rows (lines starting with `|`) before the next heading of any level count, so
    a folder named in prose or in a later section is not listed.
    """
    section = markdown_section(router_text, SCRIPT_REFERENCE_HEADING_RE)
    if section is None:
        return None
    rows = [line for line in section.splitlines() if line.lstrip().startswith("|")]
    return [token.strip() for token in re.findall(r"`([^`\n]+)`", "\n".join(rows))]


def check_script_reference_parity(root: Path) -> CheckResult:
    """Every scripts/<dir>/ with a tracked README.md has a skills/README.md Script Reference row.

    The Script Reference routes an agent from a script folder to the skill that documents its
    flags; a folder missing from it sends the agent to guess. A row naming a path under
    scripts/ that Git does not track is stale, even if it exists in the working tree.
    AGENTS.md only points at the table, so a copy there does not count.
    """
    name = "script reference parity"
    try:
        result = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", "scripts"],
                                capture_output=True, text=True, check=True)
        tokens = script_reference_tokens((root / SKILL_ROUTER_PATH).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, subprocess.CalledProcessError) as exc:
        return CheckResult(name, False, f"cannot read the Script Reference or the Git index: {exc}")
    folders, tracked = set(), set()
    for path in result.stdout.split("\0"):
        parts = path.split("/")
        if len(parts) >= 2:
            tracked.add(parts[1])  # a tracked file or folder directly under scripts/
        if len(parts) == 3 and parts[2] == "README.md":
            folders.add(parts[1])
    if tokens is None:
        return CheckResult(name, False, f"{SKILL_ROUTER_PATH}: no '## Script Reference' section")
    # `scripts/ux/*` and `scripts/ai/query_erd.py` name a folder, `scripts/validate_x.py` a file.
    named = {token.split("/")[1].rstrip("*") for token in tokens if token.startswith("scripts/")} - {""}
    failures = []
    missing = sorted(folders - named - set(SCRIPT_REFERENCE_EXEMPT))
    if missing:
        failures.append(f"{SKILL_ROUTER_PATH} Script Reference is missing "
                        f"{[f'scripts/{m}/' for m in missing]} (add a row, or an exemption with its reason)")
    stale = sorted(named - tracked)
    if stale:
        failures.append(f"{SKILL_ROUTER_PATH} Script Reference names untracked paths {[f'scripts/{s}' for s in stale]}")
    exempt_listed = sorted(set(SCRIPT_REFERENCE_EXEMPT) & named)
    if exempt_listed:
        failures.append(f"exempt but also listed: {exempt_listed}; drop the exemption")
    return CheckResult(name, bool(folders) and not failures,
                       "; ".join(failures) if failures
                       else f"{len(folders)} script folders with a README are in the Script Reference"
                       if folders else "no scripts/<dir>/README.md found")


def check_native_skill_links(root: Path) -> CheckResult:
    expected = {p.name for p in _skill_dirs(root)}
    failures = []
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--stage", "-z", "--",
             ".agents/skills", ".claude/skills", "CLAUDE.md"],
            capture_output=True, text=True, check=True)
        indexed = {}
        for record in result.stdout.split("\0"):
            if record:
                info, path = record.split("\t", 1)
                mode, _, stage = info.split()
                indexed[path] = (mode, stage)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        return CheckResult("native skill links", False, f"cannot inspect Git index: {exc}")
    for adapter in (".agents/skills", ".claude/skills"):
        directory = root / adapter
        actual = {p.name for p in directory.iterdir()} if directory.is_dir() else set()
        if actual != expected:
            failures.append(f"{adapter}: missing {sorted(expected - actual)}, unexpected {sorted(actual - expected)}")
        for name in sorted(expected & actual):
            link = directory / name
            target = f"../../{SKILLS_ROOT}/{name}"
            try:
                valid = link.is_symlink() and str(link.readlink()) == target and (link / "SKILL.md").is_file()
            except (OSError, RuntimeError):
                valid = False
            if not valid:
                failures.append(f"{adapter}/{name}: expected directory symlink to {target}")
            if indexed.get(f"{adapter}/{name}") != ("120000", "0"):
                failures.append(f"{adapter}/{name}: must be staged/tracked as mode 120000")
    claude = root / "CLAUDE.md"
    if not claude.is_symlink() or str(claude.readlink()) != AGENTS_PATH or indexed.get("CLAUDE.md") != ("120000", "0"):
        failures.append("CLAUDE.md: expected tracked symlink to AGENTS.md")
    return CheckResult("native skill links", bool(expected) and not failures,
                       "; ".join(failures) if failures else f"{len(expected) * 2} native links and CLAUDE.md verified" if expected else "no skills found")


def _mask_inline_code(text: str) -> str:
    """Mask code spans using exact delimiter runs; escapes apply only outside code."""
    parts = re.split(r"(\n[ \t]*\n)", text)
    for part_index in range(0, len(parts), 2):
        paragraph = parts[part_index]
        masked = list(paragraph)
        index = 0
        while index < len(paragraph):
            if paragraph[index] == "\\" and index + 1 < len(paragraph) and paragraph[index + 1] in "\\`":
                index += 2
                continue
            if paragraph[index] != "`":
                index += 1
                continue
            end = index + 1
            while end < len(paragraph) and paragraph[end] == "`":
                end += 1
            closing = next((m for m in re.finditer(r"`+", paragraph[end:])
                            if len(m[0]) == end - index), None)
            if closing:
                stop = end + closing.end()
                masked[index:stop] = ["\n" if ch == "\n" else " " for ch in paragraph[index:stop]]
                index = stop
            else:
                index = end
        parts[part_index] = "".join(masked)
    return "".join(parts)


def _markdown_prose(text: str) -> str:
    """Exclude comments, fenced examples, and inline code from link inspection."""
    return _mask_inline_code(_markdown_blocks(text))


def _markdown_blocks(text: str, code: list[str] | None = None) -> str:
    """Blank comments and fenced or indented code; code spans stay as written.

    The lines of code go into `code` when it is given.
    """
    code = [] if code is None else code
    # Preserve separation and paragraph boundaries: deleting a comment can turn
    # `[label]<!-- note -->(target)` into a link that the source never contained.
    text = re.sub(r"<!--.*?-->", lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)
    lines = []
    fence = None
    paragraph = False
    previous_depth = 0
    list_indents = []
    for line in text.splitlines():
        line = line.expandtabs(4)
        depth = 0
        while (not fence or depth < fence[1]) and (prefix := re.match(r"^ {0,3}>[ \t]?", line)):
            line = line[prefix.end():]
            depth += 1
        if depth != previous_depth and (depth > previous_depth or not paragraph):
            paragraph = False
            list_indents.clear()
            lines.append("")
        # Lazy continuation lines inherit the paragraph's quote container even
        # when they omit its marker; a later marker resumes that same paragraph.
        previous_depth = max(depth, previous_depth) if paragraph else depth
        if fence and depth < fence[1]:
            fence = None  # leaving a blockquote ends its unclosed fence
        indent = len(line) - len(line.lstrip(" "))
        new_block = re.match(r"^ {0,3}(?:#{1,6}(?:\s|$)|(?:[-+*]|[0-9]{1,9}[.)])(?:\s|$)|`{3,}|~{3,}|>)", line)
        if line.strip():
            while list_indents and indent < list_indents[-1]:
                if paragraph and not new_block:
                    break  # lazy paragraph continuation retains its list
                list_indents.pop()
                paragraph = False
        container_indent = list_indents[-1] if list_indents else 0
        if fence and container_indent < fence[2]:
            fence = None  # leaving a list item also ends its unclosed fence
        line = line[min(indent, container_indent):]
        if not fence:
            while (item := re.match(r"^ {0,3}(?:[-+*]|[0-9]{1,9}[.)])( +|$)", line)):
                if re.fullmatch(r" {0,3}(?:(?:\* *){3,}|(?:- *){3,}|(?:_ *){3,})", line):
                    break  # a thematic break is not a list item
                ordered = re.match(r"^ {0,3}([0-9]+)[.)]", line)
                if paragraph and (not line[item.end():].strip() or (ordered and ordered[1] != "1")):
                    break  # only nonempty items, numbered 1 if ordered, interrupt paragraphs
                # One to four spaces pad a marker; extra spaces belong to code.
                padding = len(item[1])
                consumed = item.end() - padding + (padding if 1 <= padding <= 4 else 1)
                container_indent += consumed
                list_indents.append(container_indent)
                line = line[consumed:]
                paragraph = False
                lines.append("")
        match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            marker, container_depth, fence_indent = fence
            if (depth == container_depth and match and match[1][0] == marker[0]
                    and container_indent == fence_indent and len(match[1]) >= len(marker) and not match[2].strip()):
                fence = None
            else:
                code.append(line)
            lines.append("")
            paragraph = False
        elif match and (match[1][0] != "`" or "`" not in match[2]):
            fence = (match[1], depth, container_indent)
            lines.append("")
            paragraph = False
        elif paragraph or not line.startswith(("    ", "\t")):
            lines.append(line)
            paragraph = bool(line.strip()) and not re.match(r"^ {0,3}(?:#{1,6}(?:\s|$)|(?:[-*_][ \t]*){3,}$)", line)
        else:
            code.append(line)
            lines.append("")
    return "\n".join(lines)


def _markdown_escaped(text: str, index: int) -> bool:
    start = index
    while start > 0 and text[start - 1] == "\\":
        start -= 1
    return (index - start) % 2 == 1


def _inline_link_matches(text: str, destination: re.Pattern):
    """Require balanced, unescaped label brackets before inspecting a target.

    Track images separately: links cannot contain links, but an image can occur
    inside a link or contain link text. Escaped punctuation never opens/closes a
    label; two backslashes escape each other, leaving a following bracket active.
    """
    brackets = []  # (image opener, active opener)
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text) and text[index + 1] in "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~":
            index += 2
            continue
        if char == "\n" and re.match(r"\n[ \t]*\n", text[index:]):
            brackets.clear()  # labels cannot span paragraphs
        if char == "[":
            is_image = index > 0 and text[index - 1] == "!" and not _markdown_escaped(text, index - 1)
            brackets.append((is_image, True))
        elif char == "]" and brackets:
            is_image, active = brackets.pop()
            match = destination.match(text, index + 1) if active else None
            if match:
                yield match
                if not is_image:
                    brackets = [(image, active and image) for image, active in brackets]
                index = match.end()
                continue
        index += 1


def _markdown_anchors(text: str) -> set[str]:
    """Fragments a Markdown file offers: GitHub heading slugs and explicit name/id anchors.

    Slugs are lowercase and matched case-sensitively. That is a repo convention: links
    must use the generated slug, so a miscased fragment is reported even though
    GitHub may lowercase fragments on navigation. Known limits: headings inside
    blockquotes or list items, setext headings, ``<hN id>`` ids and fences indented
    four or more spaces inside lists are not recognized, so links to them are
    reported as unresolved (use an explicit ``<a name>`` anchor instead).
    """
    anchors: set[str] = set()
    seen: dict[str, int] = {}
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            if fence is None:
                fence = marker[1]
            elif marker[1][0] == fence[0] and len(marker[1]) >= len(fence):
                fence = None
            continue
        if fence:
            continue
        anchors.update(re.findall(r"""<a\s[^>]*?(?:name|id)=["']([^"']+)["']""", line))
        heading = re.match(r"^ {0,3}#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$", line)
        if heading:
            label = re.sub(r"<[^>]+>", "", re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading[1]))
            slug = re.sub(r"[^\w\- ]", "", re.sub(r"[`*]", "", label).lower()).replace(" ", "-")
            count = seen.get(slug, 0)
            seen[slug] = count + 1
            anchors.add(slug if not count else f"{slug}-{count}")
    return anchors


def _has_unmatched_code_span(text: str) -> bool:
    """True when a backtick run has no closing run of the same length (CommonMark).

    Backslash escapes and HTML comments apply only outside code spans; inside a span
    the text is literal. Whichever of a span or a comment starts first wins.
    """
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text) and text[index + 1] in "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~":
            index += 2
        elif text.startswith("<!--", index) and "-->" in text[index + 4:]:
            index += 4 + text[index + 4:].index("-->") + 3
        elif char == "`":
            length = len(re.match(r"`+", text[index:])[0])
            closer = next((m for m in re.finditer(r"`+", text[index + length:]) if len(m[0]) == length), None)
            if closer is None:
                return True
            index += length + closer.end()
        else:
            index += 1
    return False


def _unbalanced_list_code_spans(text: str) -> list[int]:
    """Line numbers of list items whose paragraph has an unmatched code-span backtick.

    An unclosed code span in a list item swallows or splits what follows (a heading
    meant as part of an inline-code label becomes live). The paragraph is the item line
    plus following non-blank lines until a blank line, fence, heading, blockquote or
    next list item. Backtick runs are matched by length and backslash escapes apply
    only outside spans (CommonMark), so a span such as a lone backslash is balanced.
    HTML comments outside spans are skipped; fenced blocks (also inside list items) are
    skipped. Limits: a comment that spans a blank line or is unterminated is not
    skipped, and nested list indentation is not modeled.
    """
    item = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
    stop = re.compile(r"^ {0,3}(?:#{1,6}[ \t]|>|(?:[-*+]|\d+[.)])\s)")
    found: list[int] = []
    fence = None
    start = None
    lines: list[str] = []
    in_paragraph = False  # a non-item paragraph is open (only a bullet or "1." interrupts it)

    def close() -> None:
        nonlocal start
        if start is not None and _has_unmatched_code_span("\n".join(lines)):
            found.append(start)
        start = None

    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(`{3,}|~{3,})", line)
        if marker:
            close()
            in_paragraph = False
            if fence is None:
                fence = marker[1]
            elif marker[1][0] == fence[0] and len(marker[1]) >= len(fence):
                fence = None
            continue
        if fence:
            continue
        if not line.strip():
            close()
            in_paragraph = False
            continue
        if start is not None and stop.match(line):
            close()
        if start is None and item.match(line) and (not in_paragraph or re.match(r"^\s*(?:[-*+]|1[.)])\s", line)):
            start, lines = number, []
            in_paragraph = False
        elif start is None:
            in_paragraph = True
        if start is not None:
            lines.append(line)
    close()
    return found


# Angle-bracket paths may contain spaces; bare paths allow balanced parentheses
# one level deep. Optional titles are separate from the destination.
_LINK_DESTINATION = r"(<(?:\\[^\n]|[^<>\\\n])*?>|(?!<)(?:[^\s()\\]|\\.|\([^()\n]*\))+)"
_LINK_SPACING = r"[ \t]*(?:\n[ \t]*)?"
_LINK_SEPARATOR = r"(?:[ \t]+(?:\n[ \t]*)?|\n[ \t]*)"
# Escaped delimiters and nonblank line endings are valid within all titles.
_LINK_TITLE = r'''(?:"(?:\\(?:[^\n]|(?=\n))|[^"\\\n]|\n(?![ \t]*\n))*"|'(?:\\(?:[^\n]|(?=\n))|[^'\\\n]|\n(?![ \t]*\n))*'|\((?:\\(?:[^\n]|(?=\n))|[^()\\\n]|\n(?![ \t]*\n))*\))'''
_INLINE_LINK = re.compile(r"\(" + _LINK_SPACING + _LINK_DESTINATION + r"(?:" + _LINK_SEPARATOR + _LINK_TITLE + r")?" + _LINK_SPACING + r"\)")
_REFERENCE_LINK = re.compile(r"^ {0,3}\[(?:\\.|[^\]\\\n])+\]:[ \t]*(?:\n[ \t]*)?" + _LINK_DESTINATION, re.M)


def markdown_link_targets(text: str) -> list[str]:
    """Targets of the inline links and reference definitions in Markdown prose.

    Comments, fenced and indented code, and code spans are masked first
    (``_markdown_prose``); angle brackets and backslash escapes are undone. Targets are
    returned as written otherwise: URLs, fragments and %-escapes included.
    """
    prose = _markdown_prose(text)
    targets = []
    for match in [*_inline_link_matches(prose, _INLINE_LINK), *_REFERENCE_LINK.finditer(prose)]:
        raw_target = match[1][1:-1] if match[1].startswith("<") else match[1]
        targets.append(re.sub(r"\\([!\"#$%&'()*+,\-./:;<=>?@\[\\\]^_`{|}~])", r"\1", raw_target))
    return targets


def check_skill_navigation_links(root: Path) -> CheckResult:
    """Check local file targets in inline links and reference definitions.

    Scope is the public entry points plus canonical skill Markdown, not the whole
    reference corpus. A fragment on a Markdown target must match one of its headings
    (GitHub slug rules, duplicates numbered) or an explicit name/id anchor. External
    URLs and private artifact targets are excluded; this is not a general Markdown
    renderer/link crawler. The same pass flags list items with an unbalanced
    code-span backtick (see ``_unbalanced_list_code_spans``).
    """
    from urllib.parse import unquote, urlsplit

    sources = {root / p for p in NAVIGATION_ROOTS}
    sources.update((root / SKILLS_ROOT).rglob("*.md"))
    failures = []
    checked = private = 0
    anchor_cache: dict[Path, set[str]] = {}
    for path in sorted(sources):
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            failures.append(f"{rel(path, root)}: unreadable ({exc})")
            continue
        failures.extend(f"{rel(path, root)}:{n}: unbalanced backtick in a list item (unclosed code span)"
                        for n in _unbalanced_list_code_spans(raw))
        for target in markdown_link_targets(raw):
            try:
                parts = urlsplit(target)
                if parts.scheme or parts.netloc or not (parts.path or parts.fragment):
                    continue
                local = unquote(parts.path)
                resolved = (root / local.lstrip("/") if local.startswith("/") else path.parent / local).resolve() if local else path.resolve()
            except (OSError, RuntimeError, ValueError) as exc:
                failures.append(f"{rel(path, root)}: invalid link {target}: {exc}")
                continue
            if not resolved.is_relative_to(root.resolve()):
                failures.append(f"{rel(path, root)}: link escapes repository: {target}")
                continue
            if resolved.is_relative_to((root / ".agents/artifacts").resolve()):
                private += 1
                continue
            checked += 1
            if not resolved.exists():
                failures.append(f"{rel(path, root)}: missing local link target {target}")
            elif parts.fragment and resolved.suffix == ".md" and resolved.is_file():
                if resolved not in anchor_cache:
                    try:
                        anchor_cache[resolved] = _markdown_anchors(resolved.read_text(encoding="utf-8"))
                    except (OSError, UnicodeError):
                        anchor_cache[resolved] = set()
                fragment = unquote(parts.fragment)
                if fragment not in anchor_cache[resolved]:
                    if fragment.lower() in anchor_cache[resolved]:
                        failures.append(f"{rel(path, root)}: fragment '{fragment}' does not match the generated slug in {target} (repo requires lowercase)")
                    else:
                        failures.append(f"{rel(path, root)}: no heading or anchor '#{fragment}' exists in {target}")
    return CheckResult("skill navigation links", not failures,
                       "; ".join(failures) if failures else f"{checked} local link targets and their fragments resolve and no list item has an unbalanced code-span backtick; {private} private artifact links excluded; external URLs not checked")


#: Paths a skill may cite although Git does not track them: (cited path, citing file, why).
#: The first two are shell-style patterns; a cited path also matches when it is below the
#: pattern. Describe a class of paths where one exists. Where a skill names one missing path on
#: purpose, limit the entry to that file, so a citation of it anywhere else still fails.
CITED_PATH_ALLOWLIST = (
    # Never tracked: private files, run-time output and per-user files.
    (".agents/artifacts", "skills/*", "private maintainer repository, cloned here by its users"),
    ("datasets/bre", "skills/*", "run-time output, per AGENTS.md"),
    ("datasets/dx", "skills/*", "run-time output, per AGENTS.md"),
    ("datasets/sfdmu/test", "skills/*", "local scratch data plans"),
    ("robot/rlm-base/results", "skills/*", "Robot run output"),
    ("scripts/txn_data_harness/out", "skills/*", "harness run manifests"),
    ("unpackaged/post_ux/drift_report.json", "skills/*", "UX drift capture output"),
    ("*/settings.local.json", "skills/*", "per-user settings"),
    # Not paths in this repository.
    (".claude/agents", "skills/pmos-integration/*", "folder in the PMOS repository"),
    ("docs/Releases", "skills/pmos-integration/*", "folder in the PMOS repository"),
    ("docs/revenue", "skills/revenue-cloud-docs/*", "path on the developer documentation site"),
    # Files the text says are gone, not built yet, or made up for an example.
    ("*", "skills/*/references/change-log.md", "a change log names files that were later removed"),
    ("docs/references/cci-task-reference.md", "skills/doc-consistency/SKILL.md", "removed; the text says not to re-add it"),
    ("unpackaged/post_mcp_264", "skills/mcp-integration/SKILL.md", "the text says not to reintroduce it"),
    ("datasets/sfdmu/mfg/en-US/mfg-multicurrency", "skills/audit-review/references/merge-and-review-procedures.md",
     "removed; named as a past finding"),
    ("scripts/ramp_deals", "skills/ramped-quotes/references/build-sequence.md", "planned; the text says it has not merged"),
    ("tasks/rlm_render_enablement.py", "skills/release-enablement/references/auto-gen-plan.md", "planned task"),
    ("templates/flexipages/patches/example", "skills/transaction-line-editor/*", "example feature name"),
    ("datasets/sfdmu/qb/en-US/qb-myfeature", "skills/repo-integration/references/new-feature-guide.md", "example feature name"),
    ("skills/pricing-waterfall-authoring", "skills/skill-authoring/SKILL.md", "example skill name"),
    ("skills/skill-authoring/scripts", "skills/skill-authoring/*", "shows how to write <skill_dir>; the skill has no script"),
    ("scripts/apex/deleteMyFeatureData.apex", "skills/repo-integration/references/new-feature-guide.md", "example feature name"),
)

#: Folders tracked here but left out of the published copy, where skills still name them. A
#: citation inside one is allowed only where Git tracks no file in the folder other than
#: Markdown (the published copy keeps at most a short page there), so here a missing file in
#: it still fails. Entries have no trailing slash.
PUBLISHED_COPY_OMITS = ("orgs/internal", "orgs/tfid")

#: A skill's own folder, as its text writes it. The words after these two patterns end at a quote or a space.
SKILL_DIR = "<skill_dir>"
_SKILL_DIR_PATH = re.compile(re.escape(SKILL_DIR) + r"[^\s:\"'`;,()|&\\]*")
_SCRIPT_PATH = re.compile(r"(?<![\w./<>{}$~*-])(?:\./)?(?:skills/[\w-]+/)?scripts/[^\s\"'`;,()|&\\]+")
_CODE_SPAN = re.compile(r"(?<![`\\])(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)


def _cited_path_allowed(path: str, citing: str) -> bool:
    return any(fnmatch.fnmatchcase(citing, where)
               and (fnmatch.fnmatchcase(path, pattern) or fnmatch.fnmatchcase(path, pattern + "/*"))
               for pattern, where, _ in CITED_PATH_ALLOWLIST)


def check_skill_cited_paths(root: Path) -> CheckResult:
    """A repository path in a skill's code spans must be tracked by Git.

    A path is a word of a code span whose first segment is a tracked top-level folder. An
    ``#anchor``, ``:line`` or ``::NAME`` suffix is dropped. For a glob or placeholder
    (``tasks/rlm_<name>.py``) only the folders before it are checked. Git decides, not the
    disk, so untracked output that happens to exist on one workstation does not pass there
    and fail in CI.

    Two more kinds are read in fenced and indented code too: a path that starts with
    ``<skill_dir>``, which is the citing skill's folder, and one that starts with ``scripts/`` or
    ``skills/<skill>/scripts/``. ``scripts/`` always means the top-level folder, because that is what
    runs from a clone's root, so a skill's own script needs ``<skill_dir>/scripts/``.

    Limit: other paths are never checked, such as ``references/x.md``, ``../other/x.md`` or a
    misspelled top-level folder, nor any other path in fenced or indented code. A skill's own
    ``tests/`` shares a name with a top-level folder, so it is looked up in the skill's folder too.

    Not read: comments, and the generated references, whose text comes from ``cumulusci.yml``.
    """
    name = "skill cited paths"
    try:
        listing = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                                 capture_output=True, text=True, check=True).stdout
    except (OSError, UnicodeError, subprocess.CalledProcessError) as exc:
        return CheckResult(name, False, f"cannot read the Git index: {exc}")
    tracked = set(listing.split("\0")) - {""}
    if not tracked:  # for example a copy without .git inside an unrelated repository
        return CheckResult(name, False, "cannot read the Git index: it lists no files here")
    folders = {posix(parent) for path in tracked for parent in Path(path).parents} - {"."}
    known = tracked | folders
    top_level = {path for path in folders if "/" not in path}
    # The published copy keeps only a Markdown page in each left-out folder.
    left_out = {folder for folder in PUBLISHED_COPY_OMITS
                if not any(path.startswith(folder + "/") and not path.lower().endswith(".md") for path in tracked)}
    skills_root = root / SKILLS_ROOT
    generated = set(generated_reference_files(root))
    failures = []
    checked = allowed = 0
    for path in sorted(skills_root.rglob("*.md")):
        citing = rel(path, root)
        if citing in generated:
            continue
        code: list[str] = []
        try:
            text = _markdown_blocks(path.read_text(encoding="utf-8"), code)
        except (OSError, UnicodeError) as exc:
            failures.append(f"{citing}: unreadable ({exc})")
            continue
        owner = _owning_skill_dir(path, skills_root)
        in_code = "\n".join(code)
        words = [word for block in re.split(r"\n[ \t]*\n", text)
                 for span in _CODE_SPAN.finditer(block) for word in span[2].split()
                 if SKILL_DIR not in word]
        words += _SCRIPT_PATH.findall(in_code) + _SKILL_DIR_PATH.findall(text + "\n" + in_code)
        for word in words:
            word = word.strip("[]()\"',;").removeprefix("./")
            cited = word
            if word.startswith(SKILL_DIR):
                if not owner:
                    failures.append(f"{citing}: cites {word}, but is not in a skill's folder")
                    continue
                cited = rel(owner, root) + word[len(SKILL_DIR):]
            cited = re.split(r"[#:]", cited)[0].rstrip("/.")
            if "/" not in cited or cited.split("/")[0] not in top_level:
                continue
            checked += 1
            # Keep the folders before the first glob or placeholder segment.
            cited = re.split(r"/(?=[^/]*(?:[<>{}*?$…]|\.\.\.))", cited)[0]
            bases = [root, owner] if owner and cited.split("/")[0] == "tests" else [root]
            if any(rel((base / cited).resolve(), root.resolve()) in known for base in bases):
                continue
            if _cited_path_allowed(cited, citing) or any(
                    cited == folder or cited.startswith(folder + "/") for folder in left_out):
                allowed += 1
                continue
            hint = f" (a skill's own script is {SKILL_DIR}/{cited})" if owner and (owner / cited).is_file() else ""
            failures.append(f"{citing}: cites {word}, which Git does not track{hint}")
    return CheckResult(name, not failures,
                       "; ".join(failures) + " (fix or stage the path; if it is meant to be absent, add it to CITED_PATH_ALLOWLIST with the reason)"
                       if failures else f"{checked} repository paths cited in skill text checked; {allowed} absent ones allowed by CITED_PATH_ALLOWLIST or PUBLISHED_COPY_OMITS")


def run_baseline_checks(root: Path) -> list[CheckResult]:
    return [
        check_required_files(root),
        check_python_syntax(root),
        check_baseline_imports(root),
        check_optional_dependency_messages(root),
        check_manifest_high_level_keys(root),
        check_generated_reference_presence(root),
        check_readme_explains_check_modes(root),
        check_skill_subfile_registration(root),
        check_rule_table_readable(root),
        check_rule_owners(root),
        check_skill_discovery_metadata(root),
        check_native_skill_links(root),
        check_skill_index_parity(root),
        check_script_reference_parity(root),
        check_instruction_budget(root),
        check_skill_navigation_links(root),
        check_skill_cited_paths(root),
    ]


def run_full_generated_reference_check(root: Path) -> CheckResult:
    try:
        yaml_present = importlib.util.find_spec("yaml") is not None
    except Exception:
        yaml_present = False
    if not yaml_present:
        # Skip (do not fail) when PyYAML is absent — this opt-in deeper check
        # requires it, and the README documents it as skipped with guidance.
        return CheckResult("full generated-reference dry run", True, FULL_CHECK_ENV_HELP, skipped=True)
    script = root / "scripts" / "ai" / "generate_cci_reference.py"
    cmd = [sys.executable, str(script), "--dry-run"]
    try:
        proc = subprocess.run(
            cmd, cwd=str(root), text=True, capture_output=True, check=False, timeout=300
        )
    except subprocess.TimeoutExpired:
        return CheckResult("full generated-reference dry run", False, "generator timed out after 300s")
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "generator returned non-zero exit").strip()
        return CheckResult("full generated-reference dry run", False, detail)
    return CheckResult("full generated-reference dry run", True, "generate_cci_reference.py --dry-run completed")


def cmd_check(root: Path, full_generated_reference_checks: bool) -> int:
    results = run_baseline_checks(root)
    if full_generated_reference_checks:
        results.append(run_full_generated_reference_check(root))
    overall_ok = True
    skipped = 0
    for result in results:
        if result.skipped:
            marker = "SKIP"
            skipped += 1
        else:
            marker = "PASS" if result.ok else "FAIL"
        print(f"[{marker}] {result.name}: {result.detail}")
        overall_ok = overall_ok and result.ok
    failing = sum(1 for r in results if not r.ok)
    suffix = f", {skipped} skipped" if skipped else ""
    print(f"Status: {'PASS' if overall_ok else 'FAIL'} "
          f"({failing} failing of {len(results)} checks{suffix})")
    return 0 if overall_ok else 1


# ===========================================================================
# Subcommand: report  (rich Markdown report + JSON scorecard)
# ===========================================================================


@dataclass
class FileCheck:
    name: str
    ok: bool
    detail: str


@dataclass
class RuleMapping:
    rule: str
    status: str  # skill | standalone | missing
    target: str


@dataclass
class Analysis:
    root: Path
    required_files: list[FileCheck] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    agents_skill_references: list[str] = field(default_factory=list)
    missing_agents_skill_references: list[str] = field(default_factory=list)
    rule_mappings: list[RuleMapping] = field(default_factory=list)
    cci_reference_files: list[FileCheck] = field(default_factory=list)
    manifest_summary: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[str]:
        out: list[str] = []
        out.extend(c.detail for c in self.required_files if not c.ok)
        out.extend(c.detail for c in self.cci_reference_files if not c.ok)
        out.extend(
            f"AGENTS.md references missing skill file or unmatched glob: {p}"
            for p in self.missing_agents_skill_references
        )
        out.extend(
            f"{m.rule} has no corresponding skill or stand-alone note"
            for m in self.rule_mappings if m.status == "missing"
        )
        # "unknown" means the rules table could not be read at all, so every
        # mapping is unverified rather than absent. Counting only "missing"
        # would render red rows while reporting overall PASS -- the same silent
        # failure this analyzer was repaired for. One error names the structural
        # cause instead of repeating it per rule.
        out.extend(sorted({
            f"rule coverage unverifiable: {m.target}"
            for m in self.rule_mappings if m.status == "unknown"
        }))
        # A row naming a skill file that isn't there is worse than a blank cell:
        # it reads as covered. Only path existence distinguishes them.
        out.extend(
            f"{m.rule} maps to a skill file that does not exist: {m.target}"
            for m in self.rule_mappings if m.status == "broken"
        )
        return out

    @property
    def passed(self) -> bool:
        return not self.errors


def extract_agents_skill_references(agents_text: str, root: Path) -> list[str]:
    """Advertised ``skills/*.md`` references from AGENTS.md prose.

    Fenced code blocks are stripped first, and glob/template tokens are
    ignored, so only concrete skill-file references are checked.
    """
    skill_dirs = first_level_skill_dirs(root)
    prose = strip_fenced_code(agents_text)
    refs: set[str] = set()
    for match in BACKTICK_MD_RE.finditer(prose):
        token = match.group(1).strip()
        if not looks_like_concrete_path(token):
            continue
        if token.startswith("skills/"):
            refs.add(token)
            continue
        if token.startswith(("docs/", ".github/", ".claude/", "scripts/", "templates/")):
            continue
        first = token.split("/", 1)[0]
        if "/" in token and first in skill_dirs:
            refs.add(f"skills/{token}")
    return sorted(refs)


def normalize_equivalent_skill(cell: str) -> tuple[str, str]:
    lowered = cell.lower()
    if "stand-alone" in lowered or "standalone" in lowered:
        return "standalone", cell.strip()
    # Prefer a backtick token that names a Markdown skill file; fall back to the
    # first backtick token only if no `.md` reference is present. This avoids
    # mis-reading an incidental non-skill token earlier in the cell.
    md_match = re.search(r"`([^`]+\.md)`", cell)
    match = md_match or re.search(r"`([^`]+)`", cell)
    if not match:
        return "missing", cell.strip()
    ref = match.group(1).strip()
    if ref.startswith("skills/"):
        return "skill", ref
    if ref.endswith(".md"):
        return "skill", f"skills/{ref}"
    return "missing", ref


def split_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def is_separator_row(cells: list[str]) -> bool:
    return all(set(c) <= set("-: ") and c for c in cells) if cells else False


def file_specific_rules_region(markdown: str) -> str | None:
    """Return the markdown under a 'File-Specific Rules' heading up to the next
    heading, so rule-table parsing is anchored to that section and is not
    polluted by any other pipe table that happens to mention a `.mdc` token.

    Returns ``None`` when the heading is absent. Callers must treat that as "I
    could not look", never as "the table is empty" — an earlier version fell
    back to the whole document, which silently reported all 12 rules unmapped
    once the table moved out of ``AGENTS.md``.
    """
    lines = markdown.splitlines()
    start = None
    for i, line in enumerate(lines):
        if re.match(r"^#{1,6}\s+File-Specific Rules", line):
            start = i + 1
            break
    if start is None:
        return None
    end = len(lines)
    for j in range(start, len(lines)):
        if re.match(r"^#{1,6}\s", lines[j]):
            end = j
            break
    return "\n".join(lines[start:end])


def extract_rule_mappings(
    rules_table_markdown: str | None,
    rules: Iterable[str],
    root: Path | None = None,
) -> list[RuleMapping]:
    """Map each ``.cursor/rules/*.mdc`` to its equivalent skill.

    The canonical table lives in ``skills/README.md``; ``AGENTS.md``
    has no copy. Pass ``None`` to signal the section could not be found,
    which is reported distinctly from a rule genuinely lacking a row.
    """
    if rules_table_markdown is None:
        return [
            RuleMapping(
                Path(r).name,
                "unknown",
                f"Could not locate a 'File-Specific Rules' heading in {SKILLS_README}",
            )
            for r in sorted(rules, key=lambda p: Path(p).name)
        ]

    by_rule: dict[str, tuple[str, str]] = {}
    for line in rules_table_markdown.splitlines():
        if not line.lstrip().startswith("|") or ".mdc" not in line:
            continue
        cells = split_table_row(line)
        if len(cells) < 3 or is_separator_row(cells):
            continue
        rule_match = re.search(r"`?([^`\s|]+\.mdc)`?", cells[0])
        if not rule_match:
            continue
        rule = Path(rule_match.group(1)).name
        kind, target = normalize_equivalent_skill(cells[-1])
        by_rule[rule] = (kind, target)

    results: list[RuleMapping] = []
    for rule_path in rules:
        name = Path(rule_path).name
        if name not in by_rule:
            results.append(
                RuleMapping(name, "missing", f"No row in the {SKILLS_README} File-Specific Rules table")
            )
            continue
        kind, target = by_rule[name]
        # A synthesized skill path is not evidence the file is there.
        # normalize_equivalent_skill turns any backticked `.md` token into
        # `skills/<ref>`, so `SKIL.md` and a since-renamed skill both read
        # as satisfied mappings. Resolve it when we have a root to resolve against.
        if kind == "skill" and root is not None and not (root / target).exists():
            kind = "broken"
        results.append(RuleMapping(name, kind, target))
    return sorted(results, key=lambda m: m.rule)


def analyze(root: Path) -> Analysis:
    analysis = Analysis(root=root)

    for rel_path in REQUIRED_FILES:
        exists = (root / rel_path).is_file()
        analysis.required_files.append(
            FileCheck(rel_path, exists, f"Found {rel_path}" if exists else f"Missing required file: {rel_path}")
        )

    analysis.skills = sorted_relative_files(root, SKILLS_ROOT, "**/*.md")
    analysis.rules = sorted_relative_files(root, RULES_ROOT, "*.mdc")

    agents_text = read_text(root / AGENTS_PATH)
    analysis.agents_skill_references = extract_agents_skill_references(agents_text, root)
    analysis.missing_agents_skill_references = [
        r for r in analysis.agents_skill_references if not path_reference_exists(root, r)
    ]
    analysis.rule_mappings = extract_rule_mappings(
        file_specific_rules_region(read_text(root / SKILLS_README)), analysis.rules, root
    )

    for rel_path in generated_reference_files(root):
        exists = (root / rel_path).is_file()
        analysis.cci_reference_files.append(
            FileCheck(rel_path, exists, f"Found {rel_path}" if exists else f"Missing generated CCI reference file: {rel_path}")
        )

    analysis.manifest_summary = summarize_manifest(root)
    manifest_skill_paths = analysis.manifest_summary.get("skill_paths", []) or []
    missing_paths = [p for p in manifest_skill_paths if not path_reference_exists(root, p)]
    if missing_paths:
        analysis.warnings.append("Manifest references missing skill paths: " + ", ".join(sorted(missing_paths)))

    return analysis


def _icon(ok: bool) -> str:
    return "✅" if ok else "❌"


def render_report_markdown(a: Analysis) -> str:
    lines: list[str] = [
        "# Agent Tooling Optimization Report",
        "",
        "> **Auto-generated** by `scripts/ai/analyze_agent_tooling.py report`.",
        "> Do not edit manually — re-run the analyzer after changing agent docs,",
        "> skills, rules, or the skill manifest.",
        "",
        "## Summary",
        "",
        f"- Overall status: **{'PASS' if a.passed else 'FAIL'}**",
        f"- Required files: **{sum(1 for c in a.required_files if c.ok)}/{len(a.required_files)}** present",
        f"- Skills inventoried: **{len(a.skills)}** Markdown files under `skills/`",
        f"- Cursor rules inventoried: **{len(a.rules)}** `.mdc` files under `.cursor/rules/`",
        f"- AGENTS.md skill references: **{len(a.agents_skill_references)}** checked, "
        f"**{len(a.missing_agents_skill_references)}** missing",
        f"- Generated CCI references: **{sum(1 for c in a.cci_reference_files if c.ok)}/"
        f"{len(a.cci_reference_files)}** present",
        f"- Errors: **{len(a.errors)}**",
        f"- Warnings: **{len(a.warnings)}**",
        "",
        "## Required Agent Entry Points",
        "",
    ]
    for c in a.required_files:
        lines.append(f"- {_icon(c.ok)} `{c.name}` — {c.detail}")

    lines += ["", "## Skill Inventory", ""]
    lines += [f"- `{s}`" for s in a.skills] or ["- (none found)"]

    lines += ["", "## Cursor Rule Inventory", ""]
    lines += [f"- `{r}`" for r in a.rules] or ["- (none found)"]

    lines += ["", "## AGENTS.md Skill Reference Check", ""]
    for ref in a.agents_skill_references:
        ok = ref not in a.missing_agents_skill_references
        lines.append(f"- {_icon(ok)} `{ref}`")
    if not a.agents_skill_references:
        lines.append("- (no concrete skill references found)")

    lines += [
        "", "## Cursor Rule Coverage", "",
        "Each `.cursor/rules/*.mdc` is checked against the `skills/README.md` "
        "File-Specific Rules table for an equivalent skill or an explicit stand-alone note. See "
        "`.agents/context/rule-skill-coverage.md` for the full coverage matrix and "
        "recommendations.", "",
    ]
    for m in a.rule_mappings:
        if m.status == "skill":
            lines.append(f"- ✅ `{m.rule}` — mapped to `{m.target}`")
        elif m.status == "standalone":
            lines.append(f"- ✅ `{m.rule}` — explicit stand-alone note")
        else:
            lines.append(f"- ❌ `{m.rule}` — {m.target}")

    lines += ["", "## Generated CCI Reference Files", ""]
    for c in a.cci_reference_files:
        lines.append(f"- {_icon(c.ok)} `{c.name}` — {c.detail}")

    m = a.manifest_summary
    lines += [
        "", "## Skill Manifest Snapshot", "",
        f"- Present: **{m.get('present', False)}**",
        f"- Manifest version: `{m.get('manifest_version')}`",
        f"- Last verified: `{m.get('last_verified')}`",
        f"- Manifest skill count: **{m.get('skill_count', 0)}**",
    ]
    for sid in m.get("skill_ids", []) or []:
        lines.append(f"  - `{sid}`")

    lines += ["", "## Findings", ""]
    if a.errors:
        lines += ["### Errors", ""]
        lines += [f"- ❌ {e}" for e in a.errors]
    else:
        lines.append("- ✅ No blocking errors found.")
    if a.warnings:
        lines += ["", "### Warnings", ""]
        lines += [f"- ⚠️ {w}" for w in a.warnings]

    lines += [
        "", "## Notes", "",
        "- Generated by `scripts/ai/analyze_agent_tooling.py report`.",
        "- `report` needs no third-party dependencies. It parses the skill manifest "
        "with PyYAML when installed, otherwise with a line-oriented fallback that "
        "gives the same summary for the current manifest.",
        "",
    ]
    return "\n".join(lines)


def to_scorecard(a: Analysis) -> dict[str, Any]:
    return {
        "status": "pass" if a.passed else "fail",
        "counts": {
            "required_files_present": sum(1 for c in a.required_files if c.ok),
            "required_files_total": len(a.required_files),
            "skills_markdown_files": len(a.skills),
            "cursor_rules": len(a.rules),
            "agents_skill_references": len(a.agents_skill_references),
            "missing_agents_skill_references": len(a.missing_agents_skill_references),
            "generated_cci_reference_files_present": sum(1 for c in a.cci_reference_files if c.ok),
            "generated_cci_reference_files_total": len(a.cci_reference_files),
            "errors": len(a.errors),
            "warnings": len(a.warnings),
        },
        "required_files": {c.name: c.ok for c in a.required_files},
        "skills": a.skills,
        "rules": a.rules,
        "agents_skill_references": {
            "checked": a.agents_skill_references,
            "missing": a.missing_agents_skill_references,
        },
        "rule_mappings": [
            {"rule": m.rule, "status": m.status, "target": m.target} for m in a.rule_mappings
        ],
        "generated_cci_reference_files": {c.name: c.ok for c in a.cci_reference_files},
        "manifest": a.manifest_summary,
        "errors": a.errors,
        "warnings": a.warnings,
    }


def cmd_report(root: Path, do_check: bool, do_json: bool) -> int:
    a = analyze(root)
    report = root / REPORT_PATH
    scorecard = root / SCORECARD_PATH
    report.parent.mkdir(parents=True, exist_ok=True)
    scorecard.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(render_report_markdown(a), encoding="utf-8")
    scorecard.write_text(json.dumps(to_scorecard(a), indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if do_json:
        print(json.dumps(to_scorecard(a), indent=2, sort_keys=True))
    else:
        print(f"Wrote {REPORT_PATH}")
        print(f"Wrote {SCORECARD_PATH}")
        print(f"Status: {'PASS' if a.passed else 'FAIL'} ({len(a.errors)} errors, {len(a.warnings)} warnings)")

    if do_check and not a.passed:
        return 1
    return 0


# ===========================================================================
# Subcommand: coverage  (rule / skill coverage matrix)
# ===========================================================================

COVERAGE_HEADER = (
    "> **Auto-generated** by `scripts/ai/analyze_agent_tooling.py coverage`.\n"
    "> Do not edit manually — re-run the analyzer after changing `AGENTS.md`, "
    "`.cursor/rules/`, or `skills/README.md`."
)


@dataclass(frozen=True)
class RuleInfo:
    path: str
    name: str
    globs: tuple[str, ...]
    equivalent_skill: str
    standalone: bool
    has_do_not: bool
    listed_in_skill_readme: bool
    owner: str


@dataclass(frozen=True)
class RecommendedSkillRule:
    skill_path: str
    suggested_rule: str
    suggested_globs: tuple[str, ...]
    owner: str
    reason: str


@dataclass(frozen=True)
class HighRiskPath:
    path: str
    owner: str
    source: str
    expected_rule: str
    explicit_analyzer_check: str
    reason: str


RECOMMENDED_SKILL_RULES: tuple[RecommendedSkillRule, ...] = (
    RecommendedSkillRule("schema-validation/SKILL.md", "schema-validation.mdc",
        ("docs/erds/**", "scripts/erd/**/*.py"), "Schema Validation",
        "ERD/schema files are safety-critical and the skill has no file-triggered rule today."),
    RecommendedSkillRule("release-enablement/SKILL.md", "release-enablement.mdc",
        ("docs/enablement/**", "docs/salesforce/**"), "Release Enablement",
        "Enablement docs have release-specific source/extract conventions that are easy to miss."),
    RecommendedSkillRule("rlm-business-apis/SKILL.md", "rlm-business-apis.mdc",
        ("postman/**",), "Business APIs",
        "API collections benefit from endpoint/auth/query guardrails at edit time."),
    RecommendedSkillRule("pmos-integration/SKILL.md", "pmos-integration.mdc",
        (".claude/skill-manifest.yml",), "PMOS Integration",
        "The cross-repo skill manifest is a single integration point with no auto-injected rule."),
    RecommendedSkillRule("revenue-cloud-docs/SKILL.md", "revenue-cloud-docs.mdc",
        ("docs/salesforce/**", "docs/enablement/**"), "Revenue Cloud Docs",
        "Grounding product claims against Salesforce Help is high-risk but not file-triggered."),
    RecommendedSkillRule("repo-integration/references/ux-assembly-retrieve.md", "post-ux-generated-output.mdc",
        ("unpackaged/post_ux/**",), "UX Assembly",
        "`unpackaged/post_ux/` is generated output and should warn on any direct edit."),
)

HIGH_RISK_PATHS: tuple[HighRiskPath, ...] = (
    HighRiskPath("unpackaged/post_ux/**", "UX Assembly", "AGENTS.md DO NOT #1 and Repository Layout",
        "post-ux-generated-output.mdc", "", "Generated UX output must not be edited directly."),
    HighRiskPath("force-app/**/profiles/*.profile-meta.xml", "UX Assembly / Profiles", "AGENTS.md DO NOT #2",
        "force-app-profile-safety.mdc", "", "Force-app profiles should stay classAccesses-only; layout/application visibility belongs in templates."),
    HighRiskPath("force-app/**/*.object-meta.xml", "UX Assembly / Objects", "AGENTS.md DO NOT #3",
        "force-app-object-safety.mdc", "", "Object actionOverrides/compact layout assignment belong in templates, not force-app objects."),
    HighRiskPath("datasets/sfdmu/**/export.json", "SFDMU Data Plans", "AGENTS.md SFDMU v5 critical rules",
        "sfdmu-export-json.mdc", "scripts/validate_sfdmu_v5_datasets.py", "SFDMU v5 operation/externalId/deleteOldData choices can be destructive."),
    HighRiskPath("datasets/sfdmu/**/*.csv", "SFDMU Data Plans", "AGENTS.md SFDMU v5 critical rules",
        "sfdmu-csv-data.mdc", "scripts/validate_sfdmu_v5_datasets.py", "CSV header/composite key drift can break idempotency or data loads."),
    HighRiskPath("tasks/**/*.py", "CCI Orchestration", "AGENTS.md Org Identity: CCI vs SF CLI",
        "cci-python-tasks.mdc", "", "Python CCI tasks must not pass access tokens to sf CLI commands."),
    HighRiskPath("templates/flexipages/**", "UX Assembly", "AGENTS.md DO NOT #6",
        "ux-templates.mdc", "", "EmailTemplatePage flexipages cannot deploy via Metadata API."),
    HighRiskPath("**/rlm.network-meta.xml", "PRM Network", "AGENTS.md DO NOT #7",
        "network-email-safety.mdc", "", "Network metadata must keep placeholder emails; the deploy task substitutes the org's value in the package."),
)

# Matched in order against "<rule name> <skill path>", first hit wins, so keep more
# specific keywords ahead of ones they contain. A stand-alone rule (no skill) with no
# match gets DEFAULT_OWNER. A rule that maps to a skill with no match gets
# UNMAPPED_OWNER instead, and the `rule owners` check fails on it, so the miss is
# reported rather than defaulted: add an entry here when that happens.
OWNER_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("sfdmu", "SFDMU Data Plans"), ("cci", "CCI Orchestration"), ("apex", "Apex"),
    ("lwc", "Lightning Web Components"), ("ux", "UX Assembly"), ("robot", "Robot Testing"),
    # Ahead of the generic "doc", which these names, or a page of theirs (working-documents.md), contain.
    ("revenue-cloud-docs", "Revenue Cloud Docs"), ("document-generation", "Document Generation"),
    ("todo-tracker", "Todo Tracker"),
    ("doc", "Doc Consistency"), ("schema", "Schema Validation"), ("release", "Release Enablement"),
    ("business", "Business APIs"), ("pmos", "PMOS Integration"),
    ("context", "Context Service"),
)
DEFAULT_OWNER = "Repository Integration"
UNMAPPED_OWNER = "Unassigned (no OWNER_KEYWORDS entry)"


def extract_frontmatter(text: str) -> str:
    # Strip a leading UTF-8 BOM and tolerate CRLF / an optional trailing newline
    # after the closing fence, so a rule file's globs are not silently dropped.
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---"):
        return ""
    match = re.match(r"^---\n(.*?)\n---\s*(?:\n|$)", text, flags=re.DOTALL)
    return match.group(1) if match else ""


def _split_flow_list(inline: str) -> list[str]:
    """Split a YAML inline flow-list body on commas at brace/quote depth 0.

    Keeps brace expansions (``*.{html,js}``) and quoted items intact instead of
    splitting on every comma.
    """
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    quote = ""
    for ch in inline:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
            continue
        if ch in "'\"":
            quote = ch
            buf.append(ch)
        elif ch in "{[(":
            depth += 1
            buf.append(ch)
        elif ch in "}])":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append("".join(buf))
    return [p.strip().strip("'\"") for p in parts if p.strip()]


def parse_globs(frontmatter: str) -> tuple[str, ...]:
    lines = frontmatter.splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("globs:"):
            continue
        inline = stripped.split(":", 1)[1].strip()
        if inline:
            # Strip surrounding flow-list brackets: globs: [a/**, b/**]
            if inline.startswith("[") and inline.endswith("]"):
                inline = inline[1:-1]
            return tuple(_split_flow_list(inline))
        globs: list[str] = []
        for child in lines[index + 1:]:
            if not child.startswith((" ", "\t")):
                break
            child_stripped = child.strip()
            if child_stripped.startswith("-"):
                globs.append(child_stripped[1:].strip().strip("'\""))
        return tuple(globs)
    return ()


def has_do_not_section(text: str) -> bool:
    return bool(re.search(r"^##+\s+DO NOT\b", text, flags=re.MULTILINE | re.IGNORECASE))


def parse_rule_table(markdown: str) -> dict[str, dict[str, Any]]:
    """Parse Markdown rule tables (columns: Rule, Triggers On, Equivalent Skill).

    The Equivalent Skill cell is classified with ``normalize_equivalent_skill``
    (shared with the report subcommand), so a stand-alone note that merely
    *mentions* a skill (e.g. "complements `repo-integration/SKILL.md`") is
    recorded as stand-alone rather than as that skill.
    """
    rows: dict[str, dict[str, Any]] = {}
    region = file_specific_rules_region(markdown)
    if region is None:
        return rows
    for line in region.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = split_table_row(line)
        if len(cells) < 3 or is_separator_row(cells):
            continue
        if cells[0].lower() in {"rule", "rule file", "i need to..."}:
            continue
        rule_match = re.search(r"`?([^`\s|]+\.mdc)`?", cells[0])
        if not rule_match:
            continue
        name = Path(rule_match.group(1)).name
        # The Equivalent Skill cell is the LAST column; use cells[-1] (matching
        # extract_rule_mappings) so a stray pipe in the Triggers cell can't make
        # the two subcommands read different cells and disagree.
        kind, _target = normalize_equivalent_skill(cells[-1])
        skill = ""
        if kind == "skill":
            # Preserve the cell's own (relative) skill path for display.
            skill_match = re.search(r"`?([^`\s|]+\.md)`?", cells[-1])
            skill = skill_match.group(1) if skill_match else ""
        rows[name] = {
            "triggers": cells[1],
            "skill": skill,
            "standalone": kind == "standalone",
        }
    return rows


def infer_owner(rule_name: str, skill_path: str) -> str:
    """Owner for a rule; UNMAPPED_OWNER when a skill-mapped rule has no keyword.

    Only a stand-alone rule (no ``skill_path``) falls back to DEFAULT_OWNER.
    Defaulting a skill-mapped rule would report an owner nobody determined.
    """
    haystack = f"{rule_name} {skill_path}".lower()
    for keyword, owner in OWNER_KEYWORDS:
        if keyword in haystack:
            return owner
    return UNMAPPED_OWNER if skill_path else DEFAULT_OWNER


def glob_covers(rules: list[RuleInfo], candidate: str) -> bool:
    """True if any rule glob matches the candidate high-risk path.

    This is an intentional approximation: ``fnmatch`` has no path-segment
    awareness (``*`` spans ``/``), so coverage matching errs toward broad. It is
    a planning aid for the coverage report, not an access-control decision.
    """
    normalized = candidate.rstrip("/")
    samples = {
        normalized,
        normalized.replace("**", "x").replace("*", "x"),
        normalized.replace("**/", ""),
    }
    for rule in rules:
        for pattern in rule.globs:
            if pattern == candidate:
                return True
            for sample in samples:
                # fnmatchcase (not fnmatch) skips os.path.normcase, so coverage
                # matching is case-sensitive and identical on every platform.
                if fnmatch.fnmatchcase(sample, pattern):
                    return True
    return False


def collect_rules(root: Path) -> list[RuleInfo]:
    # `skills/README.md` is the sole owner of the File-Specific Rules
    # table; AGENTS.md has no copy and is not parsed for rule rows.
    readme_rules = parse_rule_table(read_text(root / SKILLS_README))
    rules_dir = root / RULES_ROOT

    rules: list[RuleInfo] = []
    for rule_path in sorted(rules_dir.glob("*.mdc")):
        text = read_text(rule_path)
        name = rule_path.name
        readme_row = readme_rules.get(name, {})
        skill = readme_row.get("skill") or ""
        rules.append(RuleInfo(
            path=rel(rule_path, root),
            name=name,
            globs=parse_globs(extract_frontmatter(text)),
            equivalent_skill=skill,
            standalone=bool(readme_row.get("standalone")),
            has_do_not=has_do_not_section(text),
            listed_in_skill_readme=name in readme_rules,
            owner=infer_owner(name, skill),
        ))
    return rules


def _md_escape(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", "<br>")


def _yes_no(value: bool) -> str:
    return "Yes" if value else "No"


def _format_globs(globs: tuple[str, ...]) -> str:
    return "<br>".join(f"`{g}`" for g in globs) if globs else "—"


def render_coverage_markdown(root: Path) -> str:
    rules = collect_rules(root)
    rule_names = {r.name for r in rules}
    rules_not_in_readme = [r for r in rules if not r.listed_in_skill_readme]
    recommended_gaps = [g for g in RECOMMENDED_SKILL_RULES if g.suggested_rule not in rule_names]
    high_risk_gaps = [
        risk for risk in HIGH_RISK_PATHS
        if not glob_covers(rules, risk.path) and not risk.explicit_analyzer_check
    ]

    lines: list[str] = [
        "# Rule / Skill Coverage Matrix", "", COVERAGE_HEADER, "",
        "## Summary", "",
        f"- Cursor rule files found: **{len(rules)}**",
        f"- Rules not listed in `skills/README.md`: **{len(rules_not_in_readme)}**",
        f"- Recommended skill rules still missing: **{len(recommended_gaps)}**",
        f"- High-risk AGENTS.md paths lacking both a rule and analyzer check: **{len(high_risk_gaps)}**",
        "",
        "## Rule Matrix", "",
        "| Rule file path | Glob pattern | Equivalent skill path | Has DO NOT section "
        "| Listed in skill README | Recommended owner/domain |",
        "|---|---|---|---|---|---|",
    ]
    for r in rules:
        if r.standalone:
            equiv = "(stand-alone)"
        elif r.equivalent_skill:
            equiv = f"`{r.equivalent_skill}`"
        else:
            equiv = "—"
        lines.append("| " + " | ".join([
            f"`{r.path}`", _format_globs(r.globs), equiv,
            _yes_no(r.has_do_not),
            _yes_no(r.listed_in_skill_readme), _md_escape(r.owner),
        ]) + " |")

    lines += ["", "## Flags", "", "### 1. Rules not listed in the skill README", ""]
    if rules_not_in_readme:
        for r in rules_not_in_readme:
            lines.append(f"- `{r.path}` — owner/domain: **{r.owner}**; add it to "
                         "`skills/README.md` or document why it is intentionally omitted.")
    else:
        lines.append("- None.")

    lines += [
        "", "### 2. Skills with no corresponding rule where file-specific "
        "auto-injection would reduce risk", "",
        "| Skill path | Suggested rule | Suggested glob(s) | Owner/domain | Reason |",
        "|---|---|---|---|---|",
    ]
    if recommended_gaps:
        for g in recommended_gaps:
            lines.append("| " + " | ".join([
                f"`{g.skill_path}`", f"`{g.suggested_rule}`", _format_globs(g.suggested_globs),
                _md_escape(g.owner), _md_escape(g.reason),
            ]) + " |")
    else:
        lines.append("| — | — | — | — | None. |")

    lines += [
        "", "### 3. High-risk paths from AGENTS.md that lack a rule or explicit analyzer check", "",
        "| Path | Owner/domain | AGENTS.md source | Expected rule | Explicit analyzer check | Reason |",
        "|---|---|---|---|---|---|",
    ]
    if high_risk_gaps:
        for risk in high_risk_gaps:
            lines.append("| " + " | ".join([
                f"`{risk.path}`", _md_escape(risk.owner), _md_escape(risk.source),
                f"`{risk.expected_rule}`",
                f"`{risk.explicit_analyzer_check}`" if risk.explicit_analyzer_check else "—",
                _md_escape(risk.reason),
            ]) + " |")
    else:
        lines.append("| — | — | — | — | — | None. |")

    lines += [
        "", "## Notes", "",
        "- `Listed in skill README` is true when the rule filename is present in the "
        "File-Specific Rules table in `skills/README.md`, which is the sole "
        "owner of that table. `AGENTS.md` has no copy and is not parsed here.",
        "- High-risk path coverage is satisfied by either a matching `.cursor/rules/*.mdc` "
        "glob or an explicit analyzer/validator script listed in this report.",
        "",
    ]
    return "\n".join(lines)


def cmd_coverage(root: Path, dry_run: bool, output: Path | None) -> int:
    # An unreadable rules table means coverage is *unknown*, not empty: a matrix
    # asserting every rule is unlisted is a confidently wrong artifact, written
    # to disk, exit 0. Guard on the *outcome* (did rows parse?) rather than on
    # the heading, because the failure this repo actually produces is "leave a
    # pointer heading, move the table" -- which is exactly what AGENTS.md does
    # today. A heading-only guard passes that case and writes the wrong matrix.
    ok, detail = rule_table_readable(root)
    if not ok:
        print(
            f"ERROR: {detail} No coverage matrix was written — generating one "
            "would report every rule as unlisted. Restore the table in "
            f"{SKILLS_README}, or update SKILLS_README/the heading matcher.",
            file=sys.stderr,
        )
        return 1
    report = render_coverage_markdown(root)
    if dry_run:
        print(report, end="" if report.endswith("\n") else "\n")
        return 0
    out_path = Path(os.path.abspath(output)) if output is not None else (root / COVERAGE_PATH)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    print(f"Wrote {rel(out_path, root)}")
    return 0


# ===========================================================================
# CLI
# ===========================================================================


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze the repository's AI-agent tooling surface. "
                    "Defaults to the stdlib-only 'check' gate when no subcommand is given.",
    )
    parser.add_argument("--repo-root", type=Path, default=None,
                        help="Repository root (default: auto-detect from this script).")
    sub = parser.add_subparsers(dest="command")

    p_check = sub.add_parser("check", help="stdlib-only pass/fail gate (default)")
    p_check.add_argument("--full-generated-reference-checks", action="store_true",
                         help="also dry-run generate_cci_reference.py (requires PyYAML/CumulusCI)")

    p_report = sub.add_parser("report", help="write Markdown report + JSON scorecard")
    p_report.add_argument("--check", action="store_true", dest="report_check",
                          help="exit non-zero if blocking errors are found")
    p_report.add_argument("--json", action="store_true", dest="report_json",
                          help="print the scorecard JSON to stdout")

    p_cov = sub.add_parser("coverage", help="write the rule/skill coverage matrix")
    p_cov.add_argument("--dry-run", action="store_true", help="print the matrix instead of writing it")
    p_cov.add_argument("--output", type=Path, default=None, help="override the output path")

    sub.add_parser("all", help="run check, then report, then coverage")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv if argv is not None else sys.argv[1:])
    root = (args.repo_root or find_repo_root()).resolve()
    command = args.command or "check"

    if command == "check":
        return cmd_check(root, getattr(args, "full_generated_reference_checks", False))
    if command == "report":
        return cmd_report(root, getattr(args, "report_check", False), getattr(args, "report_json", False))
    if command == "coverage":
        return cmd_coverage(root, getattr(args, "dry_run", False), getattr(args, "output", None))
    if command == "all":
        # Every leg's exit code counts. `all` used to return only the check
        # gate, so `report` could print "Status: FAIL (12 errors)" and the
        # process still exited 0 -- which is how the AGENTS.md relocation broke
        # rule coverage and rode through CI green, since the workflow runs
        # exactly this subcommand. A detector that cannot fail the build is a
        # comment. `report` only propagates its errors when do_check is set.
        legs = [cmd_check(root, False)]
        print()
        legs.append(cmd_report(root, True, False))
        print()
        legs.append(cmd_coverage(root, False, None))
        return max(legs)
    parser.error(f"unknown command: {command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
