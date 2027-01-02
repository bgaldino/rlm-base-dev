#!/usr/bin/env python3
"""
skill_manifest.py — Cross-repo skill-manifest resolver.

Loads .claude/skill-manifest.yml from the current repo, resolves the local
filesystem path of every repo clone it declares (via env vars or
sibling-directory fallback), and exposes lookup helpers for skills and
grounding artifacts that need to read across the repo boundary.

The declared repos are listed in ``REPO_KEYS``.

Design references:
  - Schema: .claude/skill-manifest.yml (this repo)
  - Pattern: .agents/artifacts/topics/skills/skills-consolidation-plan.md §3
  - SSOT contract: .agents/artifacts/topics/pmos-integration/ssot-comparison.md §6
  - Phase: 6.3 (per pmos-integration.md roadmap)

Usage:
    from scripts.ai.skill_manifest import (
        load_manifest, resolve_path, resolve_grounding,
    )

    m = load_manifest()
    qb = resolve_grounding(m, repo='foundations', key='qb_scenario')
    # qb is a Path object (or None if the Foundations clone can't be found)

    if qb:
        text = qb.read_text()

CLI usage (for diagnostics):
    python scripts/ai/skill_manifest.py --check
    python scripts/ai/skill_manifest.py --list-skills foundations
    python scripts/ai/skill_manifest.py --resolve foundations/grounding/qb_scenario
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# PyYAML is optional at import time. Any import-time failure — module missing,
# a broken/partial install, a SyntaxError or runtime error in the module, or a
# find_spec error — degrades to the stdlib-only minimal fallback.
yaml = None
try:
    if importlib.util.find_spec("yaml") is not None:
        yaml = importlib.import_module("yaml")
except Exception:
    yaml = None


MANIFEST_FILENAME = ".claude/skill-manifest.yml"

# The private nested artifacts repo. The main repo gitignores it, and the working-documents
# rule requires generated working documents to live there, so tracked files legitimately
# cite paths inside it — paths a fresh clone and CI cannot have. See `auditable()` in
# `_audit_foundations` for how references into it are treated.
LOCAL_ONLY_ROOT = ".agents/artifacts"
LOCAL_ONLY_PREFIXES = (LOCAL_ONLY_ROOT + "/",)

# Repo sections the resolver knows how to discover, in manifest order. Adding a
# repo to the manifest means adding its key here too, or its clone is never
# resolved. Only ``foundations`` is required; the rest declare ``optional: true``
# and degrade to a ``[INFO]`` line when the clone is absent.
REPO_KEYS = ("foundations", "pmos")

PY_YAML_HELP = (
    "PyYAML is not available (not installed, or failed to import), so "
    "skill_manifest.py is using its minimal fallback. "
    "The fallback supports baseline diagnostics only: file presence, high-level "
    "manifest keys, repo discovery, and simple skill path listing. For full YAML "
    "support, activate the project CumulusCI environment or install PyYAML with "
    "`pipx runpip cumulusci install PyYAML`, `python -m pip install PyYAML`, or "
    "`python -m pip install cumulusci`."
)


def _strip_inline_comment(value: str) -> str:
    """Remove simple YAML comments outside quoted values for fallback parsing.

    A ``#`` only starts a comment when it is at the start of the value or
    preceded by whitespace (YAML semantics). This keeps ``#`` inside unquoted
    path fragments (e.g. ``docs/foo#section``) intact.
    """
    in_single = False
    in_double = False
    for idx, char in enumerate(value):
        if char == "'" and not in_double:
            in_single = not in_single
        elif char == '"' and not in_single:
            in_double = not in_double
        elif (
            char == "#"
            and not in_single
            and not in_double
            and (idx == 0 or value[idx - 1].isspace())
        ):
            return value[:idx].rstrip()
    return value.strip()


def _parse_scalar(value: str) -> Any:
    """Parse a tiny subset of YAML scalars used by baseline diagnostics."""
    value = _strip_inline_comment(value.strip())
    if value in ("", "null", "Null", "NULL", "~"):
        return None
    if value in ("true", "True", "TRUE"):
        return True
    if value in ("false", "False", "FALSE"):
        return False
    if value == "[]":
        return []
    if value.startswith("[") and value.endswith("]"):
        # Inline flow list. Drop empty segments so a trailing comma ("[a, b,]")
        # matches yaml.safe_load rather than injecting a None.
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part.strip()) for part in inner.split(",") if part.strip()]
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]
    # Coerce plain decimal integers (including a signed zero). Zero-padded codes
    # ("007") and underscore-grouped values ("1_000") are INTENTIONALLY kept as
    # strings to avoid corrupting identifiers; this diverges from yaml.safe_load
    # (YAML 1.1 would coerce them), but the manifest contains no such values.
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)", value):
        return int(value)
    return value


def _split_key_value(content: str) -> tuple[str, str | None]:
    """Split a ``key: value`` line at the first ``:`` that is outside quotes and
    followed by whitespace or end-of-line (YAML's mapping separator).

    Returns ``(key, value)``, or ``(content, None)`` when there is no separator
    (so a quoted key containing a colon, e.g. ``"a:b": 1``, is not split mid-key).
    """
    in_single = in_double = False
    for i, ch in enumerate(content):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if i + 1 >= len(content) or content[i + 1] in " \t":
                return content[:i], content[i + 1:]
    return content, None


def _reject_block_scalar(value: str) -> None:
    """Raise on a YAML block-scalar indicator (``|``/``>`` with optional
    chomping/indent modifiers). The fallback cannot fold multi-line block
    scalars, so fail loudly rather than silently truncating to ``|``/``>``."""
    if re.fullmatch(r"[|>][+-]?[0-9]?", value.strip()):
        raise ValueError(
            "block scalars (| or >) are not supported by the no-PyYAML "
            "fallback; install PyYAML for full manifest parsing"
        )


def _load_manifest_minimal(text: str) -> dict[str, Any]:
    """Parse the manifest without PyYAML, via a generic indent-based parser.

    Accepts the already-read manifest text (the caller reads it, so I/O errors
    are handled in one place). It supports the block-YAML subset the manifest
    uses — nested mappings, block lists (``- item``), inline flow lists
    (``[a, b]``), scalars (str/int/bool/null), quoted strings, and ``#``
    comments — and for that structure reproduces ``yaml.safe_load``. It is NOT a
    general YAML parser: anchors/aliases, merge keys, block scalars (``|``/``>``)
    and flow maps are unsupported (the manifest uses none of them). For the
    current manifest the output is verified to equal ``yaml.safe_load``.
    """
    # Tokenize: (indent, content) for non-blank, non-comment-only lines, with
    # trailing inline comments stripped (respecting quotes) so a line like
    # `key:   # note` is seen as an empty-valued key, not a scalar.
    tokens: list[tuple[int, str]] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        content = _strip_inline_comment(stripped)
        if not content:
            continue
        tokens.append((len(raw) - len(raw.lstrip(" ")), content))

    pos = [0]  # boxed index so the nested parsers can advance it

    def parse_block(indent: int) -> Any:
        if pos[0] >= len(tokens):
            return None
        content = tokens[pos[0]][1]
        if content == "-" or content.startswith("- "):
            return parse_list(indent)
        return parse_map(indent)

    def parse_map(indent: int) -> dict[str, Any]:
        result: dict[str, Any] = {}
        while pos[0] < len(tokens):
            cur_indent, content = tokens[pos[0]]
            if cur_indent != indent or content.startswith("- "):
                break
            key_raw, val_raw = _split_key_value(content)
            key = key_raw.strip()
            if len(key) >= 2 and key[0] == key[-1] and key[0] in "\"'":
                key = key[1:-1]  # unquote a quoted mapping key
            pos[0] += 1
            val = (val_raw or "").strip()
            if val == "":
                child_indent = tokens[pos[0]][0] if pos[0] < len(tokens) else -1
                result[key] = parse_block(child_indent) if child_indent > indent else None
            else:
                _reject_block_scalar(val)
                result[key] = _parse_scalar(val)
        return result

    def parse_list(indent: int) -> list[Any]:
        result: list[Any] = []
        while pos[0] < len(tokens):
            cur_indent, content = tokens[pos[0]]
            if cur_indent != indent or not (content == "-" or content.startswith("- ")):
                break
            item = content[1:].strip()
            # A mapping list item ("- key: value") starts a mapping whose keys
            # sit at indent + 2 (the columns after "- "). Quote-aware detection
            # via _split_key_value handles quoted keys that contain a colon.
            _, item_val = _split_key_value(item)
            if item_val is not None:
                tokens[pos[0]] = (indent + 2, item)
                result.append(parse_map(indent + 2))
            else:
                pos[0] += 1
                result.append(_parse_scalar(item))
        return result

    data = parse_block(0)
    return data if isinstance(data, dict) else {}

# ─── Repo discovery ─────────────────────────────────────────────────────────


@dataclass
class RepoLocation:
    """Resolved local clone of one repo declared in the manifest."""

    name: str
    role: str
    path: Path | None
    candidates_tried: list[Path]
    env_var: str | None  # which env var was tried first (if any)
    # Identity of the accepted candidate relative to the declared repo_url:
    #   "verified-remote" — git remote matches repo_url
    #   "verified-self"   — the candidate IS the repo containing this manifest
    #                       AND carries this section's repo-specific surface
    #                       (its remote only vetoes: a provable mismatch rejects)
    #   "unverified"      — structural match (strict or lenient) accepted, but
    #                       no remote/URL comparison was possible
    #   "unknown"         — no candidate accepted
    identity: str = "unknown"
    # Candidates that structurally matched but were REJECTED because their git
    # remote names a different repo than the manifest's repo_url. Each entry is
    # (path, remote_url). A stale clone of a departed maintainer's repo lands
    # here instead of silently winning discovery — the P0 failure class.
    rejected: list[tuple[Path, str]] = field(default_factory=list)


def _git_remote_url(path: Path) -> str | None:
    """Return the clone's ``remote.origin.url``, or None if unreadable.

    Uses ``git -C <path> config --get remote.origin.url`` so worktrees and
    gitfile indirection are handled by git itself. Any failure (not a git
    repo, git not installed, no origin remote) returns None — the caller
    treats that as "identity unverifiable", never as an error.
    """
    try:
        res = subprocess.run(
            ["git", "-C", str(path), "config", "--get", "remote.origin.url"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    url = res.stdout.strip()
    return url or None


# ssh://user@host/owner/repo or scp-style user@host:owner/repo (user is usually git).
# Groups: host, path.
_SSH_URL = re.compile(r"^(?:ssh://)?[^@/:]+@([^:/]+)[:/](.+)$")


def _is_ssh_form(url: str) -> bool:
    """True for an SSH remote, whose host may be an ``~/.ssh/config`` alias."""
    u = url.strip()
    return u.startswith("ssh://") or bool(_SSH_URL.match(u))


def _normalize_repo_url(url: str) -> tuple[str, str] | None:
    """Reduce a git URL to ``(host, owner/repo)`` for identity comparison.

    Handles https://host/owner/repo(.git), ssh://git@host/owner/repo(.git),
    and scp-style git@host:owner/repo(.git). Returns None if the URL doesn't
    parse into host + two path segments.
    """
    u = url.strip().rstrip("/")
    if u.endswith(".git"):
        u = u[: -len(".git")]
    m = _SSH_URL.match(u)
    if m:
        host, rest = m.group(1), m.group(2)
    else:
        m = re.match(r"^[a-z+]+://([^/]+)/(.+)$", u)
        if not m:
            return None
        # Drop userinfo (https://user@host/...), which names an account, not a host.
        host, rest = m.group(1).rsplit("@", 1)[-1], m.group(2)
    parts = [p for p in rest.split("/") if p]
    if len(parts) < 2:
        return None
    return (host.lower(), "/".join(parts[-2:]).lower())


def _repo_name(url: str) -> str | None:
    """The repo segment of a git URL (``rlm-base-dev``), or None if it won't normalize."""
    n = _normalize_repo_url(url)
    return n[1].split("/")[-1] if n else None


def _urls_equivalent(a: str, b: str) -> bool | None:
    """Compare two git URLs after normalization.

    Returns True (same repo), False (provably DIFFERENT repos), or None when
    either URL does not normalize (local-path or ``file://`` remotes, exotic
    schemes). None means "cannot compare" — callers must treat it as
    unverifiable, never as a mismatch: rejecting a legitimate clone because
    its remote is a local mirror would be a false positive.

    The same ``owner/repo`` on a different host is also None when either URL is
    SSH-form: its host can be an alias from ``~/.ssh/config``
    (``git@github.com-work:owner/repo``, common when juggling accounts), which
    names the declared host under another name and can't be resolved offline.
    Between two https URLs a different host is a different forge, so it stays
    False, as does any different ``owner/repo`` — the stale/foreign-clone case
    the rejection exists for.
    """
    na, nb = _normalize_repo_url(a), _normalize_repo_url(b)
    if na is None or nb is None:
        return None
    if na[1] != nb[1]:
        return False
    if na[0] == nb[0]:
        return True
    return None if (_is_ssh_form(a) or _is_ssh_form(b)) else False


def _declared_repo_url(repo_section: dict[str, Any]) -> str:
    """The repo URL a section declares, or "" when it declares none.

    A repo whose URL must not appear in this public manifest declares
    ``repo_url_env`` instead of ``repo_url``: the name of an environment
    variable holding the URL. A section may declare one or the other, not
    both. An unset or blank variable leaves the URL undeclared, so matching
    falls back to "unverified". A malformed declaration exits with a
    diagnostic rather than a traceback, as ``load_manifest`` does.
    """
    name = repo_section.get("name", "?")
    url = repo_section.get("repo_url")
    env_name = repo_section.get("repo_url_env")
    if url is not None and env_name is not None:
        raise SystemExit(
            f"skill_manifest.py: repo section {name!r} declares both repo_url "
            f"and repo_url_env; declare one"
        )
    if env_name is not None:
        if not isinstance(env_name, str) or not env_name.strip():
            raise SystemExit(
                f"skill_manifest.py: repo section {name!r}: repo_url_env must "
                f"name an environment variable, got {env_name!r}"
            )
        return os.environ.get(env_name.strip(), "").strip()
    if url is not None and not isinstance(url, str):
        raise SystemExit(
            f"skill_manifest.py: repo section {name!r}: repo_url must be a "
            f"string, got {url!r}"
        )
    return (url or "").strip()


def _discover_repo(
    repo_section: dict[str, Any], manifest_root: Path | None = None
) -> RepoLocation:
    """Resolve a manifest repo entry to a local Path, trying candidates in order.

    Relative hints (e.g. ``../pmos-revenue-cloud``) anchor against
    ``manifest_root`` (the directory containing ``.claude/skill-manifest.yml``),
    NOT the process cwd. This keeps ``--check`` and the documented sibling-
    directory fallback stable regardless of which subdirectory the caller is
    in (``docs/``, ``scripts/``, etc.).

    For the section describing the repo that contains the manifest, that repo
    itself is tried before any hint, env-var hints included: from inside a
    Foundations checkout the Foundations clone is the tree being checked. The
    env vars still direct discovery of the OTHER repo.
    """
    hints: list[str] = repo_section.get("local_path_hints", []) or []
    candidates: list[Path] = []
    env_var: str | None = None

    for hint in hints:
        # Skip non-string hints (a malformed manifest could yield ints/lists),
        # which would otherwise raise TypeError in expanduser/expandvars.
        if not isinstance(hint, str):
            continue
        # Expand env vars and ~. If the var is unset, expandvars leaves "$FOO"
        # as-is; we filter those out below.
        expanded = os.path.expandvars(os.path.expanduser(hint))
        if "$" in expanded:
            # Unresolved var; remember which one so the diagnostic is helpful
            if env_var is None and hint.startswith("$"):
                env_var = hint.split("/")[0].lstrip("$")
            continue
        p = Path(expanded)
        if not p.is_absolute() and manifest_root is not None:
            p = (manifest_root / p).resolve()
        candidates.append(p)

    # Phase 6.3 transition: only Foundations ships the manifest today.
    # For the OTHER repo (the one whose clone we're trying to find from
    # this one's manifest), accept a directory that looks like the right repo
    # even without the manifest file — we'll know it's the right repo because
    # the manifest declared its repo name, and we can sanity-check via a
    # well-known marker (.claude/skills or a root skills/).
    repo_name = repo_section.get("name", "")
    declared_url = _declared_repo_url(repo_section)
    rejected: list[tuple[Path, str]] = []

    def _is_this_section(cand: Path) -> bool:
        """Whether ``cand`` carries the agent surface only this section's repo has.

        The manifest ships identically in both repos, so being the repo that
        contains it cannot say which section it satisfies. Foundations has a
        root ``skills`` folder and PMOS does not; Foundations ALSO has
        ``.claude/skills`` (discovery links), so PMOS's surface alone would
        match a Foundations checkout — PMOS requires the absence of Foundations'
        too. The surface is only a first test: should PMOS grow a root
        ``skills`` it would pass for Foundations here, which is why ``_identity_of`` still
        rejects a self root whose remote names a different repo. The names
        are matched literally, so a new section needs its surface added here or
        it simply gets no self-first treatment.
        """
        has_root_skills = (cand / "skills").is_dir()
        if repo_name == "pmos-revenue-cloud":
            return (cand / ".claude" / "skills").is_dir() and not has_root_skills
        if repo_name == "rlm-base-dev":
            return has_root_skills
        return False

    # The repo containing this manifest is checked first for the section that
    # describes it, ahead of every hint. A worktree, or a clone under another
    # directory name, is otherwise not named by any hint: the sibling and home
    # hints then point at a DIFFERENT checkout of the same repo (another branch,
    # possibly someone's uncommitted tree), and the audit would run against it.
    if manifest_root is not None and _is_this_section(manifest_root):
        self_root = manifest_root.resolve()
        candidates = [self_root] + [c for c in candidates if c.resolve() != self_root]

    def _identity_of(cand: Path) -> str | None:
        """Classify a structurally-matching candidate against repo_url.

        Returns "verified", "unverified", or None (= REJECT: the clone's
        remote provably names a different repo). Structural matching alone
        is what let a departed maintainer's stale clone win discovery and
        silently supply outdated grounding — the P0 failure class — so a
        readable remote that disagrees with the declared repo_url disqualifies
        the candidate outright.
        """
        remote = _git_remote_url(cand)
        same = _urls_equivalent(remote, declared_url) if remote and declared_url else None
        if (
            manifest_root is not None
            and cand.resolve() == manifest_root.resolve()
            and _is_this_section(cand)
        ):
            # The repo containing this manifest is itself — but only for the
            # section that actually DESCRIBES this repo (see _is_this_section).
            # Accepted when its remote can't be compared (an SSH alias) and when
            # only the owner differs: a contributor's fork, which CONTRIBUTING.md
            # has them clone, is this repo. A different repo NAME still rejects:
            # the surface test is structural, and structure alone is what this
            # check exists not to trust.
            if same is False and _repo_name(remote) != _repo_name(declared_url):
                rejected.append((cand, remote))
                return None
            return "verified-self"
        if same is False:
            rejected.append((cand, remote))
            return None
        if same:
            return "verified-remote"
        # No remote, no declared URL, or not comparable (local-path/file://
        # mirror, exotic scheme, SSH alias). Not a provable mismatch — fall back
        # to the documented unverified acceptance rather than rejecting.
        return "unverified"

    for cand in candidates:
        if not cand.is_dir():
            continue
        # Strict match: manifest already shipped here
        if (cand / MANIFEST_FILENAME).is_file():
            identity = _identity_of(cand)
            if identity is None:
                continue
            return RepoLocation(
                name=repo_name or "<unknown>",
                role=repo_section.get("role", "<unknown>"),
                path=cand,
                candidates_tried=candidates,
                env_var=env_var,
                identity=identity,
                rejected=rejected,
            )
        # Lenient match: the directory exists and carries a marker this repo
        # section declares as distinctive of itself (Foundations names a
        # skill folder under its root skills/, PMOS names .claude/skills/). Declaring the marker in the manifest keeps
        # this generic — a new repo needs no code change here. A section with no
        # `clone_markers` gets the strict match above and nothing else.
        markers = repo_section.get("clone_markers") or []
        if any(
            (cand / marker).exists()
            for marker in markers
            if isinstance(marker, str) and marker
        ):
            identity = _identity_of(cand)
            if identity is None:
                continue
            return RepoLocation(
                name=repo_name or "<unknown>",
                role=repo_section.get("role", "<unknown>"),
                path=cand,
                candidates_tried=candidates,
                env_var=env_var,
                identity=identity,
                rejected=rejected,
            )

    return RepoLocation(
        name=repo_section.get("name", "<unknown>"),
        role=repo_section.get("role", "<unknown>"),
        path=None,
        candidates_tried=candidates,
        env_var=env_var,
        rejected=rejected,
    )


# ─── Manifest loading ───────────────────────────────────────────────────────


def find_manifest(start: Path | None = None) -> Path:
    """Walk up from `start` (default: cwd) looking for .claude/skill-manifest.yml."""
    cwd = (start or Path.cwd()).resolve()
    for d in [cwd, *cwd.parents]:
        candidate = d / MANIFEST_FILENAME
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(
        f"No {MANIFEST_FILENAME} found walking up from {cwd}. "
        "Run this from inside a Foundations or PMOS clone, or set "
        "FOUNDATIONS_REPO_ROOT / PMOS_REPO_ROOT explicitly."
    )


def parse_manifest_text(text: str) -> dict[str, Any]:
    """The manifest's text as a mapping: no file, environment or clone is looked at.

    PyYAML when it is installed, the stdlib fallback otherwise; text one of them refuses
    is not retried with the other. A root that is not a mapping is an empty one. Raises
    ValueError for text that cannot be parsed.
    """
    try:
        data = _load_manifest_minimal(text) if yaml is None else yaml.safe_load(text)
    except Exception as exc:
        # Any parse failure, an over-nested manifest or an unsupported block scalar
        # included, becomes one kind of error rather than a raw traceback.
        raise ValueError(str(exc)) from exc
    return data if isinstance(data, dict) else {}


def load_manifest(path: Path | None = None) -> dict[str, Any]:
    """Load and lightly normalize the manifest. Discovers repo locations."""
    manifest_path = path or find_manifest()
    # Read once, with a guard, so an unreadable manifest produces a clear
    # diagnostic (not a traceback) in both the PyYAML and fallback paths.
    try:
        manifest_text = manifest_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SystemExit(f"skill_manifest.py: cannot read {manifest_path}: {exc}")
    if yaml is None:
        print(PY_YAML_HELP, file=sys.stderr)
    try:
        data = parse_manifest_text(manifest_text)
    except ValueError as exc:
        raise SystemExit(f"skill_manifest.py: cannot parse {manifest_path}: {exc}")

    # Stash where we found it so callers can debug
    data["_manifest_path"] = str(manifest_path)
    manifest_root = manifest_path.parent.parent  # .claude/skill-manifest.yml -> repo root
    data["_self_repo_root"] = str(manifest_root)

    # Discover each declared repo's clone, anchoring relative hints to the
    # manifest's repo root (NOT process cwd) so discovery is stable from any
    # subdirectory.
    for key in REPO_KEYS:
        # An empty repo section parses to None; only resolve when the section
        # is actually a mapping.
        if isinstance(data.get(key), dict):
            data[key]["_resolved"] = _discover_repo(data[key], manifest_root)

    return data


# ─── Lookup helpers ─────────────────────────────────────────────────────────


def resolve_repo_root(manifest: dict[str, Any], repo: str) -> Path | None:
    """Return the local Path for the named repo's clone, or None if not found."""
    section = manifest.get(repo)
    if not section:
        return None
    resolved: RepoLocation | None = section.get("_resolved")
    if resolved is None or resolved.path is None:
        return None
    return resolved.path


def resolve_path(
    manifest: dict[str, Any], repo: str, relative_path: str
) -> Path | None:
    """Resolve a manifest-relative path to an absolute Path, if the clone exists."""
    root = resolve_repo_root(manifest, repo)
    if root is None:
        return None
    return root / relative_path


def resolve_grounding(
    manifest: dict[str, Any], repo: str, key: str
) -> Path | dict[str, Path] | None:
    """Look up a grounding artifact by key (e.g. 'qb_scenario') and resolve it.

    Returns a single ``Path`` for entries with a single ``path:`` value (or a
    bare string). Returns a ``dict[str, Path]`` for STRUCTURED entries that
    expose multiple paths under named sub-keys (e.g.
    ``cci_reference: {tasks: ..., flows: ..., flags: ...}``) — the dict maps
    each sub-key whose value looks like a filesystem path to its resolved
    absolute ``Path``. Returns ``None`` if the key is missing or the entry
    contains no resolvable paths.

    Callers expecting a single Path should check ``isinstance(result, Path)``
    before treating it as one.
    """
    section = manifest.get(repo, {})
    grounding = section.get("grounding") or section.get("context_files") or {}
    entry = grounding.get(key)
    if entry is None:
        return None
    if isinstance(entry, str):
        return resolve_path(manifest, repo, entry)
    if isinstance(entry, dict):
        if "path" in entry and isinstance(entry["path"], str):
            return resolve_path(manifest, repo, entry["path"])
        # Structured entry: collect every value that looks like a relative
        # filesystem path (string containing '/' or ending in a known
        # extension). Skip metadata fields (counts, status, etc.).
        resolved: dict[str, Path] = {}
        for sub_key, sub_val in entry.items():
            if not isinstance(sub_val, str):
                continue
            if "/" not in sub_val and not sub_val.endswith((
                ".md", ".json", ".yml", ".yaml", ".py", ".txt"
            )):
                continue
            p = resolve_path(manifest, repo, sub_val)
            if p is not None:
                resolved[sub_key] = p
        return resolved or None
    return None


def list_skills(manifest: dict[str, Any], repo: str) -> list[dict[str, Any]]:
    """Return the list of skill entries for a given repo."""
    return list(manifest.get(repo, {}).get("skills", []) or [])


def find_skill(
    manifest: dict[str, Any], repo: str, skill_id: str
) -> dict[str, Any] | None:
    """Find a skill entry by id within the named repo."""
    for entry in list_skills(manifest, repo):
        if entry.get("id") == skill_id:
            return entry
    return None


def resolve_skill(
    manifest: dict[str, Any], repo: str, skill_id: str
) -> Path | None:
    """Resolve a skill SKILL.md to an absolute Path."""
    entry = find_skill(manifest, repo, skill_id)
    if entry is None:
        return None
    rel = entry.get("path")
    if not rel:
        return None
    return resolve_path(manifest, repo, rel)


# ─── Diagnostics CLI ────────────────────────────────────────────────────────


def _cli_check(manifest: dict[str, Any]) -> int:
    """Verify both repos can be located; print a status report.

    A repo section may declare ``optional: true`` in the manifest. Absent
    optional clones are reported as ``[INFO]`` lines and DO NOT fail the
    check (exit 0); only absent required clones fail. This matches the
    PMOS-as-optional contract documented in ``pmos-integration/SKILL.md``
    and the manifest's PMOS section header.
    """
    print(f"Manifest: {manifest['_manifest_path']}")
    print(f"Manifest version: {manifest.get('manifest_version', '?')}")
    print(f"Last verified: {manifest.get('last_verified', '?')}")
    print()

    overall_ok = True
    for key in REPO_KEYS:
        section = manifest.get(key, {})
        resolved: RepoLocation | None = section.get("_resolved")
        is_optional = bool(section.get("optional", False))
        if resolved is None:
            # Section missing entirely. Always fatal even for "optional" repos,
            # because the manifest itself is malformed.
            print(f"  [ERROR] {key}: section missing in manifest")
            overall_ok = False
            continue
        for rej_path, rej_remote in resolved.rejected:
            print(
                f"  [WARN]  {key}: REJECTED candidate {rej_path} — its git remote "
                f"({rej_remote}) names a different repo than the declared repo_url. "
                f"A stale/foreign clone at a hint path must not win discovery; "
                f"remove or re-clone it."
            )
        if resolved.path is None:
            if is_optional:
                print(
                    f"  [INFO]  {key} ({resolved.name}): clone not found "
                    f"(optional — degrading gracefully)"
                )
                print(f"          tried: {[str(p) for p in resolved.candidates_tried]}")
                if resolved.env_var:
                    print(f"          to enable, set env var: {resolved.env_var}")
                # Do not flip overall_ok for optional misses.
            else:
                print(f"  [ERROR] {key} ({resolved.name}): required clone not found")
                print(f"          tried: {[str(p) for p in resolved.candidates_tried]}")
                if resolved.env_var:
                    print(f"          consider setting env var: {resolved.env_var}")
                overall_ok = False
        else:
            tag = "OK-OPT" if is_optional else "OK"
            print(f"  [{tag:6s}] {key}: {resolved.path}")
            if resolved.identity == "verified-remote":
                print("          identity: verified (git remote matches repo_url)")
            elif resolved.identity == "verified-self":
                print(
                    "          identity: verified (this clone contains this "
                    "manifest and the section's repo surface; its remote names "
                    "the same repo, possibly a fork, or cannot be compared)"
                )
            else:
                print(
                    "          identity: UNVERIFIED — no remote/URL comparison "
                    "was possible (unreadable git remote, no repo_url or unset "
                    "repo_url_env, "
                    "a remote form that does not normalize, e.g. a "
                    "local-path/file:// mirror, or an SSH host alias such as "
                    "git@github.com-work:owner/repo); structural match accepted. "
                    "Confirm this clone is the declared repo."
                )
                url_env = section.get("repo_url_env")
                if isinstance(url_env, str) and not _declared_repo_url(section):
                    print(
                        f"          to verify it, set env var {url_env.strip()} "
                        f"to the repo's remote URL"
                    )
            if key == "pmos":
                skills_dir = resolved.path / ".claude" / "skills"
                if skills_dir.is_dir():
                    n = sum(
                        1
                        for d in skills_dir.iterdir()
                        if d.is_dir() and (d / "SKILL.md").is_file()
                    )
                    print(f"          skills on disk: {n} (measured, not hand-kept)")

    audited = _audit_foundations(manifest)
    generated = _audit_generated(manifest)
    fields = _audit_fields(manifest)
    return 0 if audited and generated and fields and overall_ok else 1


#: Who may read a skill entry. Only `public` belongs in this tracked manifest; `internal`
#: and `artifacts` entries belong in a private overlay.
VISIBILITIES = ("public", "internal", "artifacts")


def _audit_fields(manifest: dict[str, Any]) -> bool:
    """Check the hand-kept fields consumers read: each skill entry's `visibility`, `home`
    and `ssot_domain`, and `foundations.condensations`.

    `visibility` defaults to public and must be public here: this manifest is public, so
    any other value is a leak. `home` names a repo section (default: the section the entry
    sits in). An `ssot_domain` is claimed by one entry at most. Each condensation names
    two existing files, and no condensed `path` is listed twice.
    """
    problems: list[str] = []
    claims: dict[str, list[str]] = {}
    for key in REPO_KEYS:
        section = manifest.get(key)
        if not isinstance(section, dict):
            continue
        for entry in section.get("skills") or []:
            if not isinstance(entry, dict):
                continue
            where = f"{key} skill {entry.get('id')}"
            visibility = entry.get("visibility", "public")
            if visibility not in VISIBILITIES:
                problems.append(f"{where}: visibility {visibility!r} is not one of "
                                f"{', '.join(VISIBILITIES)}")
            elif visibility != "public":
                problems.append(f"{where}: visibility {visibility!r} in this public manifest; "
                                f"{visibility} entries belong only in a private overlay")
            if "home" in entry and entry["home"] not in REPO_KEYS:
                problems.append(f"{where}: home {entry['home']!r} is not one of "
                                f"{', '.join(REPO_KEYS)}")
            if "ssot_domain" in entry:
                domains = entry["ssot_domain"]
                if not isinstance(domains, list) or not all(
                        isinstance(d, str) and d.strip() for d in domains):
                    problems.append(f"{where}: ssot_domain must be a list of non-empty strings")
                else:
                    for domain in sorted(set(domains)):
                        claims.setdefault(domain, []).append(where)
    for domain, owners in sorted(claims.items()):
        if len(owners) > 1:
            problems.append(f"ssot_domain {domain!r} is claimed by {' and '.join(owners)}; "
                            f"one source of truth per domain")

    foundations = manifest.get("foundations") or {}
    resolved = foundations.get("_resolved") if isinstance(foundations, dict) else None
    root = Path(resolved.path) if resolved is not None and resolved.path else None
    items = foundations.get("condensations") if isinstance(foundations, dict) else None
    if items is not None and not isinstance(items, list):
        problems.append("foundations.condensations must be a list of {path, canonical}")
        items = []
    seen: set[str] = set()
    for index, item in enumerate(items or []):
        where = f"foundations.condensations[{index}]"
        if (not isinstance(item, dict) or set(item) != {"path", "canonical"}
                or not all(isinstance(item[k], str) and item[k] for k in item)):
            problems.append(f"{where}: must be {{path: <file>, canonical: <file>}}")
            continue
        if item["path"] in seen:
            problems.append(f"{where}: path {item['path']} is listed more than once")
        seen.add(item["path"])
        for k in ("path", "canonical"):
            if root is not None and not (root / item[k]).is_file():
                problems.append(f"{where}: {k} {item[k]} is not a file in this checkout")

    for problem in problems:
        print(f"  [ERROR] {problem}")
    if not problems:
        print("  [OK    ] skill visibility, home, ssot_domain and condensations are valid")
    return not problems


def _audit_generated(manifest: dict[str, Any]) -> bool:
    """Fail when the skill list is not what generate_skill_manifest.py would write.

    The path audit proves every declared path exists; it cannot see what is missing from
    a list. Sixteen skills had sub-files their entry never named, and that passed the
    audit for months. The generator derives ids, paths, versions, min_door, full_doors,
    mcp_measured, org_needs, sub_skills and related_skills from the skill tree, plus each
    skill's Needs line and org needs file, so comparing against its output catches an
    undeclared sub-file or skill the moment it lands. It also generates the AGENTS.md skill list and the router from each SKILL.md's
    metadata, so a skill missing from either, or stale in it, fails here too.
    """
    section = manifest.get("foundations", {})
    resolved: RepoLocation | None = section.get("_resolved")
    if resolved is None or resolved.path is None:
        return True  # the clone check already reported it
    root = Path(resolved.path)
    generator_path = Path(__file__).resolve().with_name("generate_skill_manifest.py")
    if not (root / "skills").is_dir() or not generator_path.is_file():
        print("  [INFO]  skill list not compared with the generator: no skill tree or "
              "no generate_skill_manifest.py beside this script")
        return True
    spec = importlib.util.spec_from_file_location("generate_skill_manifest", generator_path)
    generator = importlib.util.module_from_spec(spec)
    # dataclasses resolves the module's string annotations through sys.modules.
    sys.modules.setdefault(spec.name, generator)
    spec.loader.exec_module(sys.modules[spec.name])
    generator = sys.modules[spec.name]
    text = Path(manifest["_manifest_path"]).read_text(encoding="utf-8")
    try:
        result = generator.render(text, root)
        indexes = generator.render_indexes(root)
    except (SystemExit, generator.UnreadableSkillFile) as exc:
        print(f"  [ERROR] skill list cannot be generated: {exc}")
        return False
    for problem in result.problems:
        print(f"  [ERROR] skill list: {problem}")
    ok = not result.problems
    if result.text != text:
        print(f"  [ERROR] skill list is out of date (changed: "
              f"{', '.join(result.changed_ids) or 'none'}; added: "
              f"{', '.join(result.added_ids) or 'none'}). "
              f"Run: python scripts/ai/generate_skill_manifest.py")
        ok = False
    # The AGENTS.md list and the router are generated from each SKILL.md's metadata.
    for problem in indexes.problems:
        print(f"  [ERROR] skill index: {problem}")
    stale = [rel for rel, (old, new) in indexes.files.items() if old != new]
    for rel in stale:
        print(f"  [ERROR] skill index in {rel} is out of date. "
              f"Run: python scripts/ai/generate_skill_manifest.py")
    ok = ok and not indexes.problems and not stale
    if ok:
        print("  [OK    ] skill list and skill indexes match generate_skill_manifest.py")
    return ok


#: Where a repo-relative path can start. Anything outside this is prose, not a path.
_PATH_ROOTS = (
    ".agents/", ".claude/", ".cursor/", ".github/", "config/", "datasets/", "docs/",
    "force-app/", "orgs/", "postman/", "robot/", "scripts/", "skills/", "tasks/", "templates/",
    "unpackaged/",
)
#: Root-level files the manifest legitimately names. Without these, a typo in a
#: declared root file passed the audit because it matched no _PATH_ROOTS prefix.
_ROOT_FILES = ("AGENTS.md", "CLAUDE.md", "REVIEW.md", "README.md", "cumulusci.yml")


def _path_like_values(node: Any, where: str):
    """Yield (location, value) for every string in a manifest subtree that names a
    repo path. Recursive on purpose — see the caller."""
    if isinstance(node, dict):
        # ⚠ An entry that declares itself absent used to skip its WHOLE subtree, which
        # also skipped the paths it still actively claims. The former prior-GA entry
        # (help_corpus_prior_ga, removed with the 260 corpus) had that shape: status
        # not_captured, and a `partial:` path to a file that did exist and was offered
        # to consumers. Deleting or misspelling it passed --check while the audit
        # printed "all paths resolve".
        #
        # The skip bought nothing anyway: an entry declaring itself absent has its
        # path/manifest keys REMOVED from the YAML, so there was never an absent
        # path here to protect. Keep walking — what a not_captured entry still names, it still has to have.
        for key, value in node.items():
            yield from _path_like_values(value, f"{where}.{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _path_like_values(value, f"{where}[{index}]")
    elif isinstance(node, str) and (node.startswith(_PATH_ROOTS) or node in _ROOT_FILES):
        yield where, node


def _audit_foundations(manifest: dict[str, Any]) -> bool:
    """Resolve what the Foundations section CLAIMS against the working tree.

    ⚠ Clone discovery succeeding says nothing about whether the manifest is true.
    Before this audit existed, ``--check`` printed OK for two months while two
    skills present since April and May went unadvertised, the postman collection
    filenames named files that had never existed, and the prior-GA help corpus
    pointed at a directory never committed on any branch. A check that cannot
    fail is not a check.

    PMOS is deliberately not audited: its clone is optional and usually absent,
    so every path would miss for a reason that is not drift.
    """
    section = manifest.get("foundations", {})
    resolved: RepoLocation | None = section.get("_resolved")
    if resolved is None or resolved.path is None:
        return True  # nothing to audit against; the clone check already reported it
    root = Path(resolved.path)

    problems: list[str] = []

    def exists(rel: str) -> bool:
        # ⚠ A template ({release}) cannot be resolved to ONE path, but that is not a
        # reason to accept it unchecked — and it used to be: `"{" in rel or ...`
        # short-circuited to True, so `docs/enablement/{release}/never-existed.md`
        # passed and the audit still printed "all paths resolve". Unfalsifiable is
        # exactly the defect this function's own docstring was written about, one
        # level deeper: a check that cannot fail is not a check.
        #
        # A template cannot be resolved, but it CAN be falsified: expand each
        # placeholder to a glob and require at least one real match. That still
        # catches a renamed or deleted filename, which is the drift that actually
        # happens; it deliberately does not verify every release has one.
        if "{" in rel:
            pattern = re.sub(r"\{[^}]*\}", "*", rel)
            if pattern.startswith(("/", "~")):  # Path.glob rejects absolute patterns
                return False
            return any(root.glob(pattern.rstrip("/")))
        return (root / rel).exists()

    unauditable: list[str] = []

    def auditable(rel: str) -> bool:
        """False only for a path this checkout cannot possibly have.

        `.agents/artifacts/` is a separate PRIVATE repo, gitignored by the main one
        (`.gitignore`), and the working-documents rule requires generated working
        documents to live there — so tracked files legitimately cite paths inside it.
        A fresh clone and CI have no such tree, and demanding those paths resolve made
        `--check` fail for everyone but the workstation that happened to hold the clone.

        Strict where it can be: when the private tree IS present, its paths are audited
        normally, so a typo is still caught on a workstation. Only its absence downgrades
        them to a reported note — never a silent skip, which is how an unfalsifiable
        check gets built by accident.
        """
        if not rel.startswith(LOCAL_ONLY_PREFIXES):
            return True
        return (root / LOCAL_ONLY_ROOT).is_dir()

    declared = {s.get("id") for s in section.get("skills", []) or []}
    for entry in section.get("skills", []) or []:
        for rel in [entry.get("path")] + list(entry.get("sub_skills") or []) + list(
            entry.get("tooling") or []
        ):
            if not rel:
                continue
            if not auditable(rel):
                unauditable.append(f"skill {entry.get('id')}: {rel}")
            elif not exists(rel):
                problems.append(f"skill {entry.get('id')}: missing {rel}")

    on_disk = {p.parent.name for p in sorted(root.glob("skills/*/SKILL.md"))}
    for name in sorted(on_disk - declared):
        problems.append(f"{name}: has a SKILL.md but is not declared — agents cannot discover it")

    # ⚠ Every path-shaped value in the WHOLE section, found by walking — not a
    # hand-listed set of field names, and not one subtree.
    #
    # Twice now this has been narrower than its own claim. First it checked only
    # path/manifest/index plus a postman list, missing `postman_environment` — added in
    # the very same change. Then it walked `grounding` only, so skill fields like
    # `auto_generated_subfiles` and `governs`, and declared root files such as
    # AGENTS.md, still went unaudited while the output said "all paths resolve".
    # The lesson both times: scope the walk to the claim, or weaken the claim.
    for where, rel in _path_like_values(section, "foundations"):
        if not auditable(rel):
            unauditable.append(f"{where}: {rel}")
        elif not exists(rel):
            problems.append(f"{where}: missing {rel}")

    print()
    if problems:
        print(f"  [ERROR] foundations manifest does not match the working tree "
              f"({len(problems)} problem(s)):")
        for problem in problems:
            print(f"          - {problem}")
        return False
    if unauditable:
        # Printed, not swallowed: the reader is told exactly which claims went unverified
        # and why, so "all paths resolve" never covers a path nobody looked at.
        print(f"  [NOTE  ] {len(unauditable)} path(s) point into the private "
              f"{LOCAL_ONLY_ROOT} tree, which is absent here — not audited:")
        for item in unauditable:
            print(f"          - {item}")
    print(f"  [OK    ] foundations manifest matches the working tree "
          f"({len(declared)} skills declared, "
          f"{'all auditable paths resolve' if unauditable else 'all paths resolve'})")
    return True


def _cli_list_skills(manifest: dict[str, Any], repo: str) -> int:
    skills = list_skills(manifest, repo)
    if not skills:
        print(f"No skills declared for repo '{repo}'", file=sys.stderr)
        return 1
    for entry in skills:
        sid = entry.get("id", "<unnamed>")
        purpose = entry.get("purpose", "")
        path_rel = entry.get("path", "")
        resolved = resolve_skill(manifest, repo, sid)
        status = "OK" if resolved and resolved.is_file() else "MISSING"
        print(f"  [{status:7s}] {sid:30s} {purpose}")
        print(f"             {path_rel}")
    return 0


def _cli_resolve(manifest: dict[str, Any], spec: str) -> int:
    """Resolve a path spec: {repo}/{kind}/{key}.

    e.g. foundations/grounding/qb_scenario
         foundations/skills/release-enablement
         pmos/context_files/capabilities
    """
    parts = spec.split("/", 2)
    if len(parts) < 3:
        print(
            "spec must be {repo}/{kind}/{key} (e.g. foundations/grounding/qb_scenario)",
            file=sys.stderr,
        )
        return 2
    repo, kind, key = parts
    if kind in ("grounding", "context_files"):
        result = resolve_grounding(manifest, repo, key)
    elif kind == "skills":
        result = resolve_skill(manifest, repo, key)
    elif kind == "path":
        result = resolve_path(manifest, repo, key)
    else:
        print(f"unknown kind '{kind}'; use grounding|skills|path", file=sys.stderr)
        return 2
    if result is None:
        print(f"could not resolve {spec}", file=sys.stderr)
        return 1
    if isinstance(result, dict):
        # Structured grounding entry — print one line per sub-key, exit
        # non-zero if any of them don't exist.
        all_exist = True
        for sub_key, sub_path in sorted(result.items()):
            exists = sub_path.exists()
            all_exist = all_exist and exists
            print(f"{sub_key}: {sub_path}{'' if exists else '  (MISSING)'}")
        return 0 if all_exist else 1
    print(result)
    return 0 if result.exists() else 1


def main(argv: Iterable[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Cross-repo skill-manifest resolver (Foundations side)."
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true", help="verify clone discovery")
    g.add_argument(
        "--list-skills",
        choices=list(REPO_KEYS),
        help="list declared skills for a repo",
    )
    g.add_argument(
        "--resolve",
        metavar="SPEC",
        help="resolve a path spec, e.g. foundations/grounding/qb_scenario",
    )
    p.add_argument(
        "--manifest",
        type=Path,
        help="explicit manifest path (default: walk up from cwd)",
    )
    args = p.parse_args(list(argv) if argv is not None else None)

    manifest = load_manifest(args.manifest)

    if args.check:
        return _cli_check(manifest)
    if args.list_skills:
        return _cli_list_skills(manifest, args.list_skills)
    if args.resolve:
        return _cli_resolve(manifest, args.resolve)
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
