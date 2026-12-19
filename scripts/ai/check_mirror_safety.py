#!/usr/bin/env python3
"""Keep internal-source citations out of the repository, which is published to a public mirror.

Every tracked file is mirrored publicly, so a claim may be tagged with the kind of evidence
behind it (`[Platform behaviour, traced]`) but not with where an internal reader found it: a
core or monorepo path, a branch, a class and line, a ticket, a chat or an internal tool. The
behavioural claim stays; the source name goes (skill-authoring -> Source tags and open items).

What fails, on any line of a scanned text file (rule name in brackets):

* `repo`: a `p4/` depot path, a `264-patch` (or `264 patch branch`) branch, or a
  `core/<module>/java/` (or `/apex/`) or `core/<module>-udd/` source path.
* `java`: a Java source citation, `Name.java` or `.java:<line>`.
* `gus`: a GUS work item id, `W-` and six or more digits.
* `gate`: an internal gate name (`SOME_NAME_GATER`) or `@PermGuard`.
* `label`: a core label-file citation, `.xml:<line>` under a shared-labels, i18n or labels path,
  or a `industries-*.xml:<line>` label bundle.
* `chat`: a slack.com archive link.
* `denylist`: internal repository and tool names, matched from a private denylist (see below).
* `tag`: a `[Platform behaviour, traced: ...]` tag whose parameter names the source: the word
  `core`, a backticked class named for a role (`...Impl`, `...Validator`), a `.java` file, a
  `p4/` depot path or a `2NN-patch` branch, after a colon, semicolon or comma, also when the tag
  is combined (`[Help, Platform behaviour, traced: ...]`) or wrapped over lines. The bare tag, and a parameter that qualifies the behaviour
  (`traced: multiple matching rows only`), pass.
* `entity`: an entity-definition file citation, `Name.entity.xml`.
* `core`: the retired `[Core]` and `[Core: ...]` tags (and `[core:`), whatever follows the
  colon, a bare `[GUS]` tag, and the internal terms `core source`, `core UDD`, `core trace`,
  `core defines/does/sets`, `core engineer`, `core code`, `per core`, `core 2NN` and `core-traced`. Use the
  bare `[Platform behaviour, traced]`.

Each pattern is specific on purpose: it matches the shape of an internal citation, not a word
that also occurs in ordinary prose (`core` alone, `patch`, `Java`, `Slack`, a bare
`W-2`). Public names (sObjects, fields, Connect resources) are not matched unless they carry a role
suffix such as `Action` or `Service` inside a tag parameter; a name the checker cannot tell apart from a public one stays a reviewer's call.
Internal repository and tool names are not written here: they are matched from a private
denylist, one case-insensitive regex per line (`#` comments and blank lines ignored), read from
the file named by $MIRROR_SAFETY_DENYLIST, else from the maintainer's artifacts checkout
(`.agents/artifacts/tools/mirror-safety-denylist.txt`). Without one only the structural rules
run, a line on stderr says so and the verdict reads `clean (structural rules only; ...)`; that is
not a failure. CI and clones without the artifacts
checkout therefore run the structural rules only, and the maintainer runs the check with the
denylist before each push.
Not machine-checked, and so also a reviewer's call: Quip and Confluence links, GUS record links,
and people's names.

An intentional occurrence carries the marker `mirror-safety: allow` on its line, which exempts
that line only; for a tag wrapped over lines the marker goes on the line that names the source.
The Help, developer-guide and release-note captures under `docs/salesforce/<n>/` are public text
and are not scanned. This file and its test hold the patterns as fixtures, so the structural
rules skip them, but the private denylist still reads both.

Usage:
    python scripts/ai/check_mirror_safety.py                  # every tracked text file
    python scripts/ai/check_mirror_safety.py --base REF       # only lines added since merge-base(REF, HEAD)
    python scripts/ai/check_mirror_safety.py FILE...          # these files only

What each mode reads:
* whole tree: every tracked file and every untracked file that is not ignored, as it is in the
  working tree and, where git reports the two differ, as it is staged in the index.
* FILE...: the named files, read the same two ways. A named file that cannot be scanned as text
  (a binary) is an error, exit 2; a named gitlink has no text and is passed over.
* `--base REF`: the lines added since merge-base(REF, HEAD), in the working tree (untracked
  files whole) and in the index, each compared with the merge base. Each changed text is read
  whole so a tag wrapped over lines is caught; rename and copy detection and the `-diff`,
  `binary` and textconv attributes are ignored, so every new line counts as added.
Neither mode reads commit history: a citation committed and removed again in a later commit is
out of scope. A citation in both the working tree and the index is printed once, at its
working-tree line. Text is UTF-8 with undecodable bytes replaced, or UTF-16 after its byte-order
mark; a file with a NUL byte near its start is skipped as binary unless its extension is one the
repo keeps as text (`.md`, `.py`, `.yml`, ...). Each rule and the denylist also read the text
with every line break joined to a space (and the next line's indent, blockquote, comment or
list marker dropped), so a phrase soft-wrapped over two lines is caught; such a match is
reported on the first line it spans, and an allow marker does not exempt it: a wrapped match is
reported even when every line carries an allow marker, so a deliberate occurrence must sit on
one line to be allowed.
Known limits, deliberately out of scope: an index entry marked `--skip-worktree` or
`--assume-unchanged` (git does not report its working-tree changes); commit history; an empty
`MIRROR_SAFETY_DENYLIST=` value, which falls back to the default path; UTF-16 without a
byte-order mark; a file with a NUL byte near its start whose extension is not in the text list.
A whole-tree run takes about 16 seconds (measured 2026-12-19, in the gate and alone).
Output is `path:line: rule: text`. Exit codes: 0 = clean, 1 = findings, 2 = tool error.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from bisect import bisect_right
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ALLOW = "mirror-safety: allow"
# Exact paths: this tool and its fixtures hold the patterns they detect, so the structural rules
# skip them; the private denylist, which they do not hold, still reads them.
STRUCTURAL_EXEMPT = frozenset({"scripts/ai/check_mirror_safety.py",
                               "tests/test_check_mirror_safety.py"})
CAPTURED = re.compile(r"^docs/salesforce/[^/]+/(?:help|dev-guide|dev-guide-industries|"
                      r"dev-guide-contracts|release-notes)/")
TEXT_PROBE = 8192

# Not preceded by a word character or `/` or `-` (a `p4/` inside `up4/` or `grep4/` is not a
# depot path), and for names with a number, not followed by one.
_B = r"(?<![\w/-])"
RULES = (
    ("repo", re.compile(
        rf"{_B}p4/\w"
        rf"|(?<![\w.-])2\d\d(?:-patch\b| patch branch\b)|(?<![\w-])core/(?:[\w.-]+/)+(?:java|apex)/"
        rf"|(?<![\w/.-])core/[\w-]+-udd/")),
    ("entity", re.compile(r"\b\w+\.entity\.xml\b")),
    ("java", re.compile(r"\b[A-Za-z_]\w*\.java\b|\.java:\d+")),
    ("gus", re.compile(r"(?<![\w-])W-\d{6,}\b")),
    ("gate", re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*_GATER\b|@PermGuard\b")),
    ("label", re.compile(
        r"(?:shared-labels|i18n|labels)[\w./-]*(?<!-meta)\.xml:\d+"
        r"|(?<![\w.-])industries-[\w-]+\.xml:\d+")),
    ("chat", re.compile(r"\bslack\.com/archives/")),
    # The retired `[Core]` / `[Core: <source>]` tag: it named an internal source. A markdown
    # link whose text is "Core" (`[Core](url)`) is not the tag.
    ("core", re.compile(r"\[(?:[^\]\[]*[,;]\s*)?(?:Core(?:\]|:|,)|core:)(?!\()|\[GUS\b"
                        r"|(?i:\bcore (?:source|UDD|trace[sd]?|defines|does|sets|engineers?|code)\b"
                        r"|\bper core\b|\bcore-traced\b|\bcore 2\d\d\b)")),
)
# Everything after "traced" up to the closing bracket: a source word after a colon, semicolon or
# comma is a source name just the same. Between the prefix words, whitespace may carry a line's
# blockquote or comment lead (`> `, `# `, `// `, ` * `), so a tag wrapped inside one is still seen.
# Any case, and the comma before `traced` optional, so a variant spelling is the same tag.
_SEP = r"[\s>#/*]"
TAG = re.compile(rf"\[(?:[^\]\[]*[,;]{_SEP}*)?platform{_SEP}+behaviou?r{_SEP}*,?{_SEP}*traced"
                 r"([^\]]*)\]", re.IGNORECASE)
# The lead a soft-wrapped continuation line may carry (indent, blockquote, comment or list
# marker): dropped when lines are joined, so a phrase wrapped over two lines reads as one.
LEAD = re.compile(r"^[\s>#/*+-]*")
# What in a tag parameter names a source rather than qualifying the behaviour: a backticked
# class (a CamelCase name ending in a role word, so a public sObject such as `AssetStatePeriod`
# passes), or the word core, a .java file or a branch.
ROLE = (r"(?:Impl|Util|Utils|Helper|Handler|Validator|Transformer|Controller|Server|Service|"
        r"Provider|Loader|Factory|Resolver|Adapter|Action|Manager|Processor|Builder|Config|"
        r"Command|Executor|Listener|Spec|Functions)")
TAG_CLASS = re.compile(rf"`[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*{ROLE}`")
TAG_WORDS = re.compile(r"\bcores?\b|\.java\b|\bp4/|\b2\d\d-patch\b", re.IGNORECASE)

# Every rule needs one of these characters or substrings; the check keeps a scan of every
# tracked text file to seconds.
QUICK = re.compile(r"Core|core|entity\.xml|p4/|patch|GUS|\.java|W-\d|GATER|PermGuard|\.xml:|slack\.com|"
                   r"traced", re.IGNORECASE)

DENYLIST_ENV = "MIRROR_SAFETY_DENYLIST"
DENYLIST_DEFAULT = ".agents/artifacts/tools/mirror-safety-denylist.txt"
DENY = None  # compiled private denylist, set by main(); None means structural rules only


def load_denylist(environ=None):
    """(compiled regex or None, path or None) from $MIRROR_SAFETY_DENYLIST or the artifacts copy.

    One case-insensitive regex per line; `#` comments and blank lines are ignored."""
    environ = os.environ if environ is None else environ
    explicit = environ.get(DENYLIST_ENV)
    file = Path(explicit or str(REPO / DENYLIST_DEFAULT))
    if not file.is_file():
        if explicit:  # a mistyped path must not silently turn the private check off
            raise OSError(f"{DENYLIST_ENV} names a file that does not exist: {file}")
        return None, None
    rxs = []
    try:
        text = file.read_text(encoding="utf-8-sig")  # a byte-order mark is not part of line 1
    except UnicodeDecodeError as exc:
        raise ValueError(f"{file}: not UTF-8 ({exc.reason})") from exc
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line and not line.startswith("#"):
            try:
                rx = re.compile(line, re.IGNORECASE)
            except re.error as exc:
                raise ValueError(f"{file}:{number}: {exc}") from exc
            if rx.search(""):
                raise ValueError(f"{file}:{number}: pattern matches the empty string")
            rxs.append(rx)
    return (_Deny(rxs), str(file)) if rxs else (None, None)  # no patterns: same as no file


class _Deny:
    """The denylist: each line is its own pattern, so one cannot change another's flags."""

    def __init__(self, rxs):
        self.rxs = rxs

    def search(self, text):
        return any(rx.search(text) for rx in self.rxs)

    def finditer(self, text):
        for rx in self.rxs:
            yield from rx.finditer(text)


def _joined(lines):
    """The lines as one text, each continuation's lead, any allow marker and trailing blanks
    (`\r` included) dropped and its newline a space, with the offset at which each line starts."""
    parts, starts, pos = [], [], 0
    for i, line in enumerate(lines):
        part = (LEAD.sub("", line) if i else line).replace(ALLOW, "").rstrip()
        starts.append(pos)
        parts.append(part)
        pos += len(part) + 1
    return " ".join(parts), starts


def findings(text: str, structural: bool = True, spans: bool = False):
    """(line number, rule, stripped line) for each finding in `text`. With `structural` false
    only the private denylist is applied (this tool and its fixtures). With `spans`, each also
    carries the first and last line the match covers (one line unless it crosses a wrap)."""
    if not DENY and (not structural or not QUICK.search(text)):
        return
    lines = text.split("\n")
    wrapped = set()  # a tag wrapped over lines is reported on the line that names the source
    if structural:
        for m in TAG.finditer(text):
            if "\n" in m.group(0):  # every source name, on its own line: one marker hides one
                for rx in (TAG_CLASS, TAG_WORDS):
                    for named in rx.finditer(m.group(1)):
                        wrapped.add(text.count("\n", 0, m.start(1) + named.start()) + 1)
    found = {}  # line number -> rule; one finding per line
    for number, line in enumerate(lines, 1):
        if ALLOW in line:
            continue
        if number in wrapped:
            found[number] = ("tag", number, number)
            continue
        if DENY and DENY.search(line):
            found[number] = ("denylist", number, number)
            continue
        if not structural or not QUICK.search(line):
            continue
        hit = next((name for name, rx in RULES if rx.search(line)), None)
        if hit is None and any(TAG_CLASS.search(m.group(1)) or TAG_WORDS.search(m.group(1))
                               for m in TAG.finditer(line)):
            hit = "tag"
        if hit:
            found[number] = (hit, number, number)
    if len(lines) > 1:
        # A soft wrap: the same rules over the joined lines. A match inside one line was handled
        # above; one that spans lines is reported on its first line and takes no allow marker.
        # If that line already has a finding, the finding's span grows to cover the wrap.
        joined, starts = _joined(lines)
        checks = [("denylist", DENY)] if DENY else []
        if structural and QUICK.search(joined):
            checks += list(RULES)
        for name, rx in checks:
            for m in rx.finditer(joined):
                first = bisect_right(starts, m.start()) - 1
                last = bisect_right(starts, max(m.start(), m.end() - 1)) - 1
                if first != last:
                    rule, lo, hi = found.get(first + 1, (name, first + 1, first + 1))
                    found[first + 1] = (rule, min(lo, first + 1), max(hi, last + 1))
    for number in sorted(found):
        rule, lo, hi = found[number]
        yield (number, rule, lines[number - 1].strip()) + ((lo, hi) if spans else ())


def in_scope_name(name: str) -> bool:
    return not CAPTURED.match(name)


# Extensions the repo keeps as text: a file with one of them is scanned even with a NUL byte.
TEXT_EXT = frozenset({".md", ".py", ".yml", ".yaml", ".json", ".txt", ".sh", ".apex", ".cls",
                      ".xml", ".csv"})


def as_text(rel: str, data: bytes) -> str | None:
    """`data` as text to scan, or None for a binary. A UTF-16 byte-order mark is decoded as
    UTF-16; a NUL byte near the start means binary unless the name has a text extension;
    anything else is UTF-8 with undecodable bytes replaced."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    if b"\0" in data[:TEXT_PROBE] and Path(rel).suffix.lower() not in TEXT_EXT:
        return None
    return data.decode("utf-8", "replace")


def git(*args: str) -> str:
    out = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True)
    if out.returncode != 0:
        raise OSError(out.stderr.decode("utf-8", "replace").strip() or f"git {args[0]} failed")
    return out.stdout.decode("utf-8", "replace")


def tracked_scope() -> list[str]:
    """Tracked and untracked (not ignored) files, so a new document is scanned before it is added."""
    names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    return sorted({n for n in names if n and in_scope_name(n)})


def index_blobs(names: list[str]) -> dict[str, bytes | None]:
    """The staged content of each name in the index, through one `git cat-file` process. A name
    whose index entry is not a blob (a gitlink) maps to None: there is no text to scan."""
    names = [n for n in names if not n.startswith(("/", ":")) and "\n" not in n]
    if not names:
        return {}
    proc = subprocess.run(["git", "-C", str(REPO), "cat-file", "--batch"], capture_output=True,
                          input="".join(f":{n}\n" for n in names).encode())
    if proc.returncode != 0:
        raise OSError(proc.stderr.decode("utf-8", "replace").strip() or "git cat-file failed")
    out, data, pos = {}, proc.stdout, 0
    for name in names:
        end = data.index(b"\n", pos)
        line = data[pos:end]
        pos = end + 1
        if line.endswith((b" missing", b" ambiguous")):  # not in the index (an untracked name)
            continue
        oid, kind, size = line.split(b" ")  # `<oid> <type> <size>`; anything else is an error
        # A body follows for every type, not just blobs: step over it whatever it is.
        out[name] = data[pos:pos + int(size)] if kind == b"blob" else None
        pos += int(size) + 1
    return out


def contents(rel: str, staged: dict[str, bytes]) -> list[bytes]:
    """The distinct texts of `rel` to scan: the working tree file, and its staged version when
    the two differ (a citation removed only in the working tree is still in the index)."""
    found = []
    path = REPO / rel
    if path.is_file() and not path.is_symlink():
        found.append(path.read_bytes())
    if staged.get(rel) is not None and staged[rel] not in found:
        found.append(staged[rel])
    return found


HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def added_lines(merge_base: str, cached: bool = False):
    """(path, line number, text) for each line added since merge-base(base, HEAD), working tree
    included. -U0 and -z-free parsing: a path is read from the `+++ b/` header. Every file with
    a new side counts: `--no-renames` keeps diff.renames (copies included) from turning a new
    file into a rename or copy whose lines are not shown as added."""
    # Explicit prefixes: diff.noprefix and diff.mnemonicPrefix would otherwise change the headers.
    # --text --no-textconv: a `-diff`, `binary` or textconv attribute must not hide the lines.
    diff = git("-c", "core.quotepath=off", "diff", "-U0", "--no-color", "--no-ext-diff",
               "--src-prefix=a/", "--dst-prefix=b/", "--no-renames", "--diff-filter=d",
               "--text", "--no-textconv", *(["--cached"] if cached else []), merge_base)
    path, number, old_left, new_left = None, 0, 0, 0
    for line in diff.split("\n"):
        if old_left and line.startswith("-"):
            old_left -= 1  # hunk body: counted, so a content line like `++ x` is not a header
        elif new_left and line.startswith("+"):
            new_left -= 1
            if path:
                yield path, number, line[1:]
            number += 1
        elif line.startswith("+++ "):
            name = line[4:].split("\t")[0]
            if name.startswith('"'):
                name = unquote(name)
            path = name[2:] if name.startswith("b/") else None
        elif line.startswith("@@"):
            match = HUNK.match(line)
            if match:
                number = int(match.group(2))
                old_left = 1 if match.group(1) is None else int(match.group(1))
                new_left = int(match.group(3) if match.group(3) is not None else 1)


_ESC = {"t": "\t", "n": "\n", '"': '"', "\\": "\\"}


def unquote(name: str) -> str:
    """Decode a C-quoted git path (`"a\\tb"`, octal bytes) to the plain name."""
    out, body, i = bytearray(), name[1:-1], 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if nxt in _ESC:
                out += _ESC[nxt].encode()
                i += 2
                continue
            if body[i + 1:i + 4].isdigit():
                out.append(int(body[i + 1:i + 4], 8))
                i += 4
                continue
        out += ch.encode()
        i += 1
    return out.decode("utf-8", "replace")


def scan_text(rel: str, data: bytes, strict: bool = False, spans: bool = False):
    """Findings in one text of `rel`. A binary is skipped, or with `strict` (a file named on the
    command line) is an error: a file the caller asked about is never passed over silently."""
    text = as_text(rel, data)
    if text is None:
        if strict:
            raise OSError(f"{rel}: binary, cannot be scanned as text")
        return
    yield from findings(text, rel not in STRUCTURAL_EXEMPT, spans)


def scan_added(base: str):
    """Findings that fall on a line added since the merge base: in the working tree (untracked
    files whole) and in the index, each against the merge base. Each changed text is read whole
    so a wrapped tag is seen; a citation added in both is reported once, at its working-tree
    line."""
    merge_base = git("merge-base", base, "HEAD").strip()
    work: dict[str, set[int] | None] = {}
    index: dict[str, set[int]] = {}
    for into, cached in ((work, False), (index, True)):
        for path, number, _ in added_lines(merge_base, cached):
            if in_scope_name(path):
                into.setdefault(path, set()).add(number)
    for name in git("ls-files", "-z", "--others", "--exclude-standard").split("\0"):
        if name and in_scope_name(name):
            work[name] = None  # every line
    try:
        staged = index_blobs(sorted(index))
    except ValueError as exc:  # unparseable `git cat-file` output: an error, never a silent skip
        raise OSError(f"git cat-file: unexpected output ({exc})") from exc
    for path in sorted(set(work) | set(index)):
        texts = []
        file = REPO / path
        wt = file.read_bytes() if path in work and file.is_file() and not file.is_symlink() else None
        if wt is not None:
            texts.append((wt, work[path]))
        if staged.get(path) is not None and staged[path] != wt:
            texts.append((staged[path], index[path]))
        earlier = Counter()
        for position, (data, numbers) in enumerate(texts):
            for number, rule, shown, lo, hi in scan_text(path, data, spans=True):
                # Kept if any line the match covers was added: a wrap onto a new line counts.
                if numbers is not None and numbers.isdisjoint(range(lo, hi + 1)):
                    continue
                if position and earlier[(rule, shown)]:
                    earlier[(rule, shown)] -= 1
                    continue
                earlier[(rule, shown)] += not position
                yield path, number, rule, shown


def scan_files(paths, strict: bool = False):
    """Findings in each file's working-tree text and, if it differs, its staged text. `strict`
    (files named on the command line) turns a file that cannot be read into an error; a gitlink
    has no text and is passed over. A citation in both texts is reported once, at its
    working-tree line, even when an unstaged edit moved it; one only in the index is reported at
    its staged line."""
    names = [p if isinstance(p, str) else str(p) for p in paths]
    try:
        modified = set(git("diff", "--name-only", "-z").split("\0"))
    except OSError:  # not a git checkout (an extracted tree): there is no index to differ from
        modified = None
    # Named files are few, so all of them are looked up; the whole tree only where it differs.
    try:
        staged = {} if modified is None else index_blobs(
            names if strict else [n for n in names if n in modified])
    except ValueError as exc:  # unparseable `git cat-file` output: an error, never a silent skip
        raise OSError(f"git cat-file: unexpected output ({exc})") from exc
    for rel in names:
        texts = contents(rel, staged)
        if not texts and strict and not (rel in staged and staged[rel] is None):
            raise OSError(f"{rel}: no such file")
        earlier = Counter()  # (rule, text) already reported from an earlier text of this file
        for index, data in enumerate(texts):
            found = list(scan_text(rel, data, strict))
            for number, rule, shown in found:
                if index and earlier[(rule, shown)]:
                    earlier[(rule, shown)] -= 1
                    continue
                yield rel, number, rule, shown
            if not index:
                earlier.update((rule, shown) for _, rule, shown in found)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", metavar="REF",
                    help="scan only lines added since the merge base with REF")
    ap.add_argument("files", nargs="*", help="scan these files only (repo-relative or absolute)")
    args = ap.parse_args(argv)
    if args.base and args.files:
        print("error: --base and FILE arguments are exclusive", file=sys.stderr)
        return 2
    global DENY
    try:
        DENY, loaded = load_denylist()
    except (OSError, ValueError) as exc:  # a bad pattern or a non-UTF-8 file
        print(f"error: private denylist: {exc}", file=sys.stderr)
        return 2
    if loaded is None:
        print("check_mirror_safety: private denylist not loaded; structural rules only "
              f"(set {DENYLIST_ENV} or add {DENYLIST_DEFAULT}).", file=sys.stderr)
    try:
        if args.base:
            found = list(scan_added(args.base))
        elif args.files:
            names = []
            for f in args.files:
                p = Path(f).resolve()
                names.append(str(p.relative_to(REPO)) if p.is_relative_to(REPO) else f)
            found = list(scan_files((n for n in names if in_scope_name(n)), strict=True))
        else:
            found = list(scan_files(tracked_scope()))
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for path, number, rule, shown in found:
        print(f"{path}:{number}: {rule}: {shown[:160]}")
    if found:
        print(f"\ncheck_mirror_safety: {len(found)} internal-source citation(s). This repo is "
              "published to a public mirror: keep the behavioural claim, drop the source name "
              "(bare `[Platform behaviour, traced]`; skill-authoring -> Source tags). A line "
              f"that must keep one carries `{ALLOW}`.", file=sys.stderr)
        return 1
    print("check_mirror_safety: clean" if loaded else
          "check_mirror_safety: clean (structural rules only; private denylist not loaded)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
