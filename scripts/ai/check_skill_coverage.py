#!/usr/bin/env python3
"""Report what an edit to a skill dropped: names, text and routes at the base, not at the head.

Shortening a SKILL.md moves text into sub-files and rewords what stays. Each time, something can
go missing without a trace in the diff's size. For each skill whose files differ from the base:

1. NAMES. Identifiers in the skill's markdown at the base that are in none of its files now: tokens
   in code spans and code blocks (tasks, commands, flags, objects, fields, paths), link targets,
   source tags such as `[Measured: <date>, ...]`, and numbers with a unit (`40 rows`, `10 minutes`).
2. TEXT. Sentences, list items, table rows and code lines that are nowhere in the skill now. Rewording
   is legitimate, so this is a reading list: a count, or every piece with --verbose.
3. ROUTES. Sub-files that SKILL.md no longer leads to, directly or through another file of the skill;
   and, for each sub-file, the words SKILL.md used to describe it that it no longer uses.

A name or text that another skill gained in the same change is "moved", with the skill's name. One that
another skill already had is still lost here (the note says where else it is).

It compares wording, not meaning: a rule whose names all survive can still have changed, and a name that
stays in one place can have left the rule that needed it. Read the TEXT list; it does not replace a review.

Usage:
    python scripts/ai/check_skill_coverage.py --base origin/main                  # every changed skill
    python scripts/ai/check_skill_coverage.py --base origin/main --verbose <skill>
    python scripts/ai/check_skill_coverage.py --base <ref> --head <ref>           # two commits
    python scripts/ai/check_skill_coverage.py --base origin/main --strict         # exit 1 on a lost name

The base is the merge base of --base and the head; the head is the working tree unless --head is given.
Stdlib only. Exit codes: 0 = reported, 1 = --strict and a name is lost, 2 = tool error.
"""
from __future__ import annotations

import argparse
import fnmatch
import io
import posixpath
import re
import subprocess
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SUB_FOLDERS = {"references", "examples", "assets"}
SHOWN = 10  # names in one WARN line; the report above it has them all
NOT_CONTENT = re.compile(r"\A---\n.*?\n---\n|<!-- BEGIN GENERATED.*?END GENERATED[^>]*-->", re.DOTALL)
LINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(<?([^)\s>]*)[^)]*\)")
FENCE = re.compile(r"^\s*(?:> ?)*```.*?^\s*(?:> ?)*```", re.DOTALL | re.MULTILINE)
SPAN = re.compile(r"`([^`]+)`")
TAG = re.compile(r"\[(?:Measured|Help|Dev guide|Repo|Platform behaviour)\b[^\[\]]*\]")
UNITS = {"ms": "ms", "s": "second", "sec": "second", "second": "second", "min": "minute", "minute": "minute",
         "h": "hour", "hr": "hour", "hour": "hour", "day": "day", "week": "week", "month": "month",
         "year": "year", "%": "%", "percent": "%", "kb": "KB", "mb": "MB", "gb": "GB", "byte": "byte",
         "character": "character", "line": "line", "row": "row", "record": "record", "table": "table",
         "field": "field", "column": "column", "item": "item", "level": "level", "time": "time",
         "call": "call", "request": "request", "step": "step"}
AMOUNT = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)*)[\s-]*(?:(%)|(" + "|".join(u for u in UNITS if u != "%")
                    + r")s?\b)", re.IGNORECASE)
WORD = re.compile(r"[a-z]{4,}")


def git(root: Path, *args: str) -> bytes:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if proc.returncode:
        raise OSError(f"git {' '.join(args)}: {proc.stderr.decode(errors='replace').strip()}")
    return proc.stdout


def tree(root: Path, ref: str | None) -> dict[str, dict[str, str]]:
    """{skill: {path inside the skill: text}} at a commit, or in the working tree when ref is None."""
    files: dict[str, bytes] = {}
    if ref is None:
        for path in sorted((root / "skills").glob("*/**/*")):
            if path.is_file() and "__pycache__" not in path.parts:
                files[path.relative_to(root).as_posix()] = path.read_bytes()
    elif git(root, "ls-tree", ref, "skills"):
        with tarfile.open(fileobj=io.BytesIO(git(root, "archive", ref, "skills"))) as archive:
            files = {m.name: archive.extractfile(m).read() for m in archive.getmembers() if m.isfile()}
    skills: dict[str, dict[str, str]] = {}
    for name, data in files.items():
        parts = name.split("/", 2)
        if len(parts) == 3 and b"\0" not in data:
            skills.setdefault(parts[1], {})[parts[2]] = data.decode("utf-8", "replace").replace("\r\n", "\n")
    return {name: found for name, found in skills.items() if "SKILL.md" in found}


def content(text: str, skill: str, folders: set[str]) -> str:
    """The text without front matter and generated regions, its paths written one way. `folders` holds the
    skills' names and the folders their sub-files sit in: a sub-file that moved into another of them, or
    is cited from another place, keeps the same name."""
    text = NOT_CONTENT.sub("", text)
    text = re.sub(r"(?<![\w.])(?:\.\.?/)+", "", text)
    text = re.sub(rf"(?<![\w-])(?:skills/)?{re.escape(skill)}/|(?<![\w-])skills/", "", text)
    text = re.sub(rf"(?<![\w-])(?:{'|'.join(sorted(SUB_FOLDERS))})/(?=[\w-]+/)", "", text)
    some = "|".join(map(re.escape, sorted(folders, key=len, reverse=True)))
    return re.sub(rf"(?<![\w/-])(?:(?:{some})/)+(?!SKILL\.md)(?=[\w*-]+\.md)", "", text)


def flat(text: str) -> str:
    """One line, no backticks, links as label and target, amounts written one way: what a name is looked up in."""
    text = " ".join([LINK.sub(lambda m: m[1], text), *(m[2] for m in LINK.finditer(text))])
    text = re.sub(r"\s*\n[\s>]*", " ", text)
    text = re.sub(r"`(?=\w)", " ", text).replace("`", "")
    return AMOUNT.sub(lambda m: f"{m[1]} {UNITS[(m[2] or m[3]).lower()]}", re.sub(r"\s+", " ", text))


def is_name(token: str) -> bool:
    return bool(re.search(r"[A-Za-z]", token) and re.search(r"[\w][_./-][\w]|[a-z][A-Z]|^--\w|\w__\w", token))


def names(text: str) -> set[str]:
    found: set[str] = set()
    code = FENCE.findall(text)
    prose = FENCE.sub("\n", text)
    for target in (m[2] for m in LINK.finditer(prose)):
        found.add(target.partition("#")[0])
    prose = LINK.sub(lambda m: m[1], prose)
    spans = [flat(s) for s in SPAN.findall(prose)]
    found.update(s for s in spans if re.fullmatch(r"[\w$*./:-]*[A-Za-z][\w$*./:-]*", s))
    for piece in spans + [flat(c) for c in code]:
        for token in re.split(r"""[\s'"(),;=<>{}\[\]|]+""", piece):
            token = token.strip(".:!?\\")
            if is_name(token):
                found.add(token)
    line = flat(prose)
    found.update(t for t in TAG.findall(line) if not re.fullmatch(r"\[[\w ]+\]", t))
    found.update(m[0] for m in AMOUNT.finditer(line))
    return {n for n in found if n}


def holds(haystack: str, name: str) -> bool:
    if name not in haystack:
        return False
    before = r"(?<!\w)(?<!\d[.,])" if name[0].isdigit() else r"(?<!\w)"
    return re.search(rf"{before}{re.escape(name)}(?!\w)", haystack) is not None


def blocks(text: str) -> list[str]:
    """Paragraphs, list items, headings, table rows and code lines, each on one line."""
    out: list[str] = []
    para: list[str] = []
    fence = False
    for raw in [*text.splitlines(), ""]:
        line = re.sub(r"^(?:> ?)+", "", raw.strip())
        mark = line.startswith("```")
        alone = fence or line.startswith(("|", "#"))
        if para and (mark or alone or not line or re.match(r"(?:[-*]|\d+\.) ", line)):
            out.append(" ".join(para))
            para = []
        if mark:
            fence = not fence
        elif alone and line:
            out.append(line)
        elif line:
            para.append(line)
    return out


def units(text: str) -> list[str]:
    """What TEXT compares: sentences of each block; whole rows and code lines."""
    out: list[str] = []
    for block in blocks(LINK.sub(lambda m: m[1], text)):
        block = re.sub(r"^(?:#+|[-*]|\d+\.) (?:\[ \] )?|<a [^>]*></a>", "", re.sub(r"\s+", " ", block))
        parts = [block] if block.startswith("|") else re.split(r"(?<=[.:;?!])\s+(?=[A-Z*`(<\[])", block)
        out.extend(p.strip() for p in parts if len(p.strip()) > 12 and not re.fullmatch(r"[|\-: ]+", p))
    return out


def cited(files: dict[str, str], source: str, skill: str) -> set[str]:
    """The skill's files whose path `source` names, in a link, a code span or a command; globs count."""
    found: set[str] = set()
    for target in set(re.findall(r"[\w./*-]+", files[source])):
        for folder in (posixpath.dirname(source), ""):
            path = posixpath.normpath(posixpath.join(folder, target.removeprefix(f"skills/{skill}/").rstrip(".")))
            found.update([path] if path in files else fnmatch.filter(files, path) if "*" in path else [])
    return found


def reachable(files: dict[str, str], skill: str) -> set[str]:
    """The files SKILL.md leads to, directly or through another markdown file of the skill."""
    seen, todo = {"SKILL.md"}, ["SKILL.md"]
    while todo:
        source = todo.pop()
        new = cited(files, source, skill) - seen if source.endswith(".md") else set()
        seen |= new
        todo.extend(new)
    return seen


def mentions(text: str, name: str) -> list[str]:
    return [b for b in blocks(NOT_CONTENT.sub("", text)) if re.search(rf"(?<![\w-]){re.escape(name)}", b)]


def words(text: str) -> dict[str, str]:
    """{word without a final s: the word}, from prose: code spans and link targets are left out."""
    text = re.sub(r"`[^`]*`", " ", LINK.sub(lambda m: m[1], text)).lower()
    return {w.removesuffix("s"): w for w in WORD.findall(text)}


def shortened(old: dict[str, str], new: dict[str, str]) -> dict[str, list[str]]:
    """{sub-file: words}: what the base SKILL.md said where it named the file, and neither SKILL.md nor a
    README.md of the skill says anywhere now."""
    now = words("\n".join(t for f, t in new.items() if posixpath.basename(f) in ("SKILL.md", "README.md")))
    out = {}
    for path in sorted(new):
        name = posixpath.basename(path)
        if path.split("/")[0] in SUB_FOLDERS and name != "README.md":
            before = words("\n".join(mentions(old.get("SKILL.md", ""), name)))
            if gone := sorted(w for stem, w in before.items() if stem not in now):
                out[path] = gone
    return out


class Side:
    """Every skill at the base or at the head, prepared for comparison when first asked for."""

    def __init__(self, skills: dict[str, dict[str, str]], folders: set[str]):
        self.files, self.folders = skills, folders
        self.texts: dict[str, dict[str, str]] = {}
        self.flats: dict[str, str] = {}
        self.unit_sets: dict[str, set[str]] = {}
        self.file_names = {posixpath.basename(f) for files in skills.values() for f in files}

    def text(self, skill: str) -> dict[str, str]:
        if skill not in self.texts:
            self.texts[skill] = {f: content(t, skill, self.folders) for f, t in self.files.get(skill, {}).items()}
        return self.texts[skill]

    def markdown(self, skill: str) -> list[str]:
        return [t for f, t in self.text(skill).items() if f.endswith(".md")]

    def names(self, skill: str) -> set[str]:
        return set().union(*map(names, self.markdown(skill)))

    def units(self, skill: str) -> set[str]:
        if skill not in self.unit_sets:
            self.unit_sets[skill] = {u for t in self.markdown(skill) for u in units(t)}
        return self.unit_sets[skill]

    def has_name(self, skill: str, name: str) -> bool:
        if skill not in self.flats:
            self.flats[skill] = " \n ".join(map(flat, self.text(skill).values()))
        return holds(self.flats[skill], name)

    def has_unit(self, skill: str, unit: str) -> bool:
        return unit in self.units(skill)


def split_moved(gone: list[str], skill: str, base: Side, head: Side, has: str) -> tuple[dict, dict]:
    """({lost: skills that had it all along}, {moved: skills that gained it})."""
    lost, moved = {}, {}
    for item in gone:
        where = [s for s in sorted(head.files) if s != skill and getattr(head, has)(s, item)]
        gained = [s for s in where if not getattr(base, has)(s, item)]
        if gained:
            moved[item] = gained
        else:
            lost[item] = where
    return lost, moved


def compare(skill: str, base: Side, head: Side) -> dict:
    # A sub-file that no longer exists under that name was renamed: every citation had to change.
    all_names = base.names(skill) - (base.file_names - head.file_names)
    all_units = base.units(skill)
    lost, moved = split_moved(sorted(n for n in all_names if not head.has_name(skill, n)),
                              skill, base, head, "has_name")
    gone, went = split_moved(sorted(all_units - head.units(skill)), skill, base, head, "has_unit")
    old, new = base.files[skill], head.files.get(skill, {})
    stranded = sorted(f for f in set(new) - reachable(new, skill) if f.split("/")[0] in SUB_FOLDERS) if new else []
    return {"names": len(all_names), "lost": lost, "moved": moved, "units": len(all_units), "gone": gone,
            "went": went, "stranded": stranded, "shortened": shortened(old, new)}


def report(skill: str, r: dict, verbose: bool) -> None:
    print(f"## {skill}")
    print(f"names: {r['names']} at the base, {len(r['lost'])} lost, {len(r['moved'])} moved")
    for name, where in r["lost"].items():
        more = f", +{len(where) - 3}" if len(where) > 3 else ""
        print(f"  lost   {name}" + (f"  (was already in {', '.join(where[:3])}{more})" if where else ""))
    by_place: dict[str, list[str]] = {}
    for name, where in r["moved"].items():
        by_place.setdefault(", ".join(where), []).append(name)
    for where, found in by_place.items():
        print(f"  moved  {len(found)} to {where}" + (f": {', '.join(found)}" if verbose else ""))
    print(f"text: {r['units']} pieces at the base, {len(r['gone'])} not found word for word, {len(r['went'])} moved"
          + ("" if verbose or not r["gone"] else " (--verbose lists them)"))
    if verbose:
        for unit in r["gone"]:
            print(f"  gone   {unit}")
    print(f"routes: {len(r['stranded'])} sub-files SKILL.md does not lead to, "
          f"{len(r['shortened'])} described with fewer words")
    for path in r["stranded"]:
        print(f"  no way {path}")
    for path, gone in r["shortened"].items():
        print(f"  words  {path}: {', '.join(gone)}")
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("skills", nargs="*", metavar="skill", help="only these skills (default: every changed one)")
    parser.add_argument("--base", required=True, help="git ref to compare with, for example origin/main")
    parser.add_argument("--head", help="git ref to check instead of the working tree")
    parser.add_argument("--verbose", action="store_true", help="list the text that was not found and the names that moved")
    parser.add_argument("--strict", action="store_true", help="exit 1 when a name is lost")
    parser.add_argument("--root", type=Path, default=REPO)
    args = parser.parse_args(argv)
    try:
        start = git(args.root, "merge-base", args.base, args.head or "HEAD").decode().strip()
        old, new = tree(args.root, start), tree(args.root, args.head)
    except (OSError, tarfile.TarError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if unknown := sorted(set(args.skills) - set(old)):
        print(f"error: no such skill at the base: {', '.join(unknown)}", file=sys.stderr)
        return 2
    folders = SUB_FOLDERS | set(old) | set(new)
    for files in (*old.values(), *new.values()):
        folders.update(part for f in files if f.endswith(".md") for part in f.split("/")[:-1])
    base, head = Side(old, folders), Side(new, folders)
    changed = [s for s in sorted(old) if old[s] != new.get(s) and (not args.skills or s in args.skills)]
    print(f"{len(changed)} changed skill(s) compared with {start[:9]}\n")
    warnings = []
    for skill in changed:
        result = compare(skill, base, head)
        report(skill, result, args.verbose)
        if lost := list(result["lost"]):
            more = f" and {len(lost) - SHOWN} more" if len(lost) > SHOWN else ""
            warnings.append(f"WARN {skill}: {len(lost)} name(s) in no file of the skill any more: "
                            f"{', '.join(lost[:SHOWN])}{more}")
    print("\n".join(warnings) or "No name was lost.")
    return 1 if warnings and args.strict else 0


if __name__ == "__main__":
    sys.exit(main())
