#!/usr/bin/env python3
"""Say what an org must hold for a skill, and whether an org holds it.

A skill's `org_needs` names needs that `config/org_needs.json` defines.

    python3 scripts/report_org_needs.py explain --skill txn-data-harness
    python3 scripts/report_org_needs.py explain --need usage-tools
    python3 scripts/report_org_needs.py check --target-org <alias> --skill txn-data-harness
    python3 scripts/report_org_needs.py check --target-org <alias>

`explain` reads no org. For each need it gives what it stands for, the queries that show it, where
it comes from and, for a part of this repository, the CumulusCI task that puts it into an org, with
the build steps that run that task and their conditions.

`check` runs those same queries against the org you name, each need once however many skills name
it. It then sorts the needs (present, not present, could not tell) and the skills: what they
declare is there; something they declare is not; could not tell; they declare that they need
nothing; not assessed, because they have no `org_needs` key. `--skill` and `--need` can be given
more than once; without either, every need and every skill.

It is a report and changes nothing. "Not present" is no fault: an org that this repository did not
build often lacks its optional parts on purpose. The queries were measured as an admin user; as
another user, read "not present" as could not tell. A need that is present shows that the thing
exists, not that the skill will work, and `check` trusts a well-formed answer from `sf`.

It needs this repository's files (a clone or a plugin install), not a skills-only copy. The tasks
and steps are read with PyYAML; without it they are left out, and the output says so.

Org access: reads.
It runs only `sf data query`. The org is printed once, as you typed it. Nothing that `sf` gives back is
printed, neither a value nor an error: a read that fails is named by its kind. To see the error
itself, run the need's query from `explain`.

Exit codes:
  0  explain: done. check: every need asked about is present (or none is declared)
  1  check: a need is not present or could not be told, or a skill named with --skill has no org_needs key
  2  bad input, the registry or a skill's metadata cannot be used, sf is missing or cannot read the org
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "ai")]
import generate_skill_manifest as gen  # noqa: E402
from verify_org_state import Untrusted, read_org  # noqa: E402

#: How a build puts a folder into an org: the last part of a task's class path, and the option
#: that names the folder. Extract, validation and idempotency tasks name data folders too.
_PROVIDERS = {"Deploy": "path", "LoadSFDMUData": "pathtoexportjson"}
_BUILD = "prepare_rlm_org"
_KIND_WORDS = {"apex_class": "Apex class", "flow": "active flow", "permission_set": "permission set",
               "object": "object", "license": "permission set license", "field": "field"}
#: look_for type -> the field of an answer's row that holds the name. A record is known by its Id.
_ROW_KEY = {**{kind: key for kind, (_, key, _, _) in gen._NAMED.items()}, "field": "QualifiedApiName"}
_ID = re.compile(r"[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?")

#: How `check` sorts the skills, in the order it prints them.
_GROUPS = {"met": "The org holds what it declares",
           "absent": "Something it declares is not present",
           "unknown": "Could not tell",
           "none": "Declares that it needs nothing",
           "unassessed": "Not assessed (no org_needs key)"}


class Unusable(Exception):
    """The run cannot give an answer: exit 2, with this as its one line."""


class NoAnswer(Exception):
    """A read that gave nothing to judge by. Its text is one of the kinds `ask` names."""


class OneLineParser(argparse.ArgumentParser):
    """Says what is wrong with the arguments in one line, without the usage block above it."""

    def error(self, message):
        self.exit(2, f"{self.prog}: error: {' '.join(message.split())} (--help lists the options)\n")


class OneOrg(argparse.Action):
    """Refuses a second and a blank `--target-org` (argparse keeps the last without a word)."""

    def __call__(self, parser, namespace, value, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error("--target-org is given more than once; give it once")
        if not value.strip():
            parser.error("--target-org is blank, as an unset shell variable gives; name an org")
        setattr(namespace, self.dest, value)


def load(root: Path) -> tuple[dict[str, gen.Skill], dict[str, dict]]:
    """The skills by id and the registry's needs, or Unusable when the generator refuses either."""
    if not (root / gen.ORG_NEEDS).is_file():
        raise Unusable(f"{gen.ORG_NEEDS} is not here: this needs the repository's files (a clone "
                       f"or a plugin install)")
    try:
        skills, problems = gen.index_skills(root, gen._listed_files(root))
        needs, found = gen.check_org_needs(root, skills, complete=not problems)
    except OSError as exc:  # a SKILL.md that is a folder, is not UTF-8 or may not be read
        raise Unusable(f"{exc.filename or 'a skill file'} cannot be read "
                       f"({exc.strerror or type(exc).__name__})") from exc
    if problems + found:
        raise Unusable(f"{(problems + found)[0]} (all problems: python "
                       f"scripts/ai/generate_skill_manifest.py --check)")
    return {skill.id: skill for skill in skills}, needs


def describe(item: dict) -> str:
    """One thing to look for, in words: `Apex class RLM_X`."""
    kind = gen._look_for_kind(item)
    if kind == "record":
        where = " and ".join(f"{key} {text}" for key, text in item[kind]["where"].items())
        return f"{item[kind]['sobject']} record with {where}"
    return f"{_KIND_WORDS[kind]} {item[kind]}"


# --- Which build steps provide a need --------------------------------------------------------

def _map(value: object) -> dict:
    """A part of cumulusci.yml as a map. One left empty is an empty map; anything else is a TypeError."""
    if value is not None and not isinstance(value, dict):
        raise TypeError("not a map")
    return value or {}


def build_parts(loaded: dict) -> dict:
    """The tasks and flows of cumulusci.yml with every part that is read below as a map, or an error."""
    return {"tasks": {name: {**_map(task), "options": _map(_map(task).get("options"))}
                      for name, task in loaded["tasks"].items()},
            "flows": {name: {number: _map(step) for number, step in _map(_map(flow).get("steps")).items()}
                      for name, flow in loaded["flows"].items()}}


def _holds(root: Path, folder: str, item: dict) -> bool:
    """Whether `folder` holds the file behind one `look_for` item."""
    return (root / folder).is_dir() and gen._origin_problem(root, {**item, "from": folder}, {}) is None


def provider_tasks(root: Path, build: dict, item: dict) -> list[str]:
    """The tasks that deploy or load a folder holding this item's file."""
    tasks = []
    for name, task in build["tasks"].items():
        option = _PROVIDERS.get(str(task.get("class_path", "")).rpartition(".")[2])
        folder = task["options"].get(option) if option else None
        folder = folder.strip("/") if isinstance(folder, str) else ""
        source = item["from"]
        if folder and f"{folder}/".startswith(f"{source}/") and _holds(root, folder, item):
            tasks.append(name)
    return tasks


def _step(number: object, flow: str, when: object) -> str:
    text = f"step {number} of {flow}"
    if when:
        text += f" (when {str(when).replace('project_config.project__custom__', '')})"
    return text


def build_routes(build: dict, kind: str, name: str, seen: tuple[str, ...] = ()) -> list[list[str]]:
    """Each way the flows reach a task or a flow, outermost step first."""
    routes = []
    for flow, steps in build["flows"].items():
        for number, step in steps.items():
            if step.get(kind) != name or flow in seen:
                continue
            here = _step(number, flow, step.get("when"))
            above = build_routes(build, "flow", flow, (*seen, flow))
            routes += [[*route, here] for route in above] or [[here]]
    return routes


def provided_by(root: Path, build: dict, need: dict) -> list[str]:
    """One line per task that provides a part of the need, with the build steps that run it."""
    lines = []
    for item in need["look_for"]:
        for task in provider_tasks(root, build, item) if "from" in item else ():
            routes = build_routes(build, "task", task)
            full = [route for route in routes if f" of {_BUILD}" in route[0]]
            line = f"task {task}: " + ("; or ".join(", then ".join(r) for r in full or routes)
                                       or "no flow runs it")
            if line not in lines:
                lines.append(line)
    return lines


def look_up(root: Path, needs: dict[str, dict]) -> tuple[dict[str, list[str]], str]:
    """(the `provided_by` lines of each need, "") or ({}, why they are left out).

    The steps are an extra of the report, so nothing in cumulusci.yml may end it: whatever goes
    wrong while the file is read or walked leaves them out for every need.
    """
    try:
        import yaml
        build = build_parts(yaml.safe_load((root / "cumulusci.yml").read_text(encoding="utf-8")))
        return {need_id: provided_by(root, build, need) for need_id, need in needs.items()}, ""
    except ImportError:
        return {}, "PyYAML is not installed"
    except Exception:  # noqa: BLE001 - see above
        return {}, "cumulusci.yml has no tasks or no flows that can be read"


# --- The two reports -------------------------------------------------------------------------

def origin_lines(need: dict, brought: list[str] | None, why_not: str) -> list[str]:
    """Where a need comes from and what would bring it (`look_up`), one line each."""
    lines = [f"comes from: {need['source']}"]
    folders = list(dict.fromkeys(item["from"] for item in need["look_for"] if "from" in item))
    features = list(dict.fromkeys(item["scratch_feature"] for item in need["look_for"]
                                  if "scratch_feature" in item))
    if folders:
        lines.append(f"in this repository: {', '.join(folders)}")
        lines += ([f"brought by: {line}" for line in brought]
                  or ["brought by: no deploy or load task of cumulusci.yml names it"]
                  if brought is not None else [f"brought by: not looked up, {why_not}"])
    if features:
        lines.append(f"on a new scratch org: the scratch feature {', '.join(features)}")
    if not folders and not features:
        lines.append("no folder or scratch feature of this repository is recorded for it: ask the "
                     "org's administrator")
    return lines


def explain(root: Path, chosen: list[str], skills: dict, needs: dict) -> None:
    brought, why_not = look_up(root, {need_id: needs[need_id] for need_id in chosen})
    for need_id in chosen:
        need = needs[need_id]
        print(f"{need_id}: {need['title']}")
        print(f"  declared by: {', '.join(s.id for s in skills.values() if need_id in (s.org_needs or ()))}")
        for item in need["look_for"]:
            print(f"  stands for: {describe(item)}")
        for query, present in gen.need_queries(need):
            print(f"  query: {query}\n    when present: {present}")
        for line in origin_lines(need, brought.get(need_id), why_not):
            print(f"  {line}")
        print()


def ask(org: str, query: str, read=read_org) -> list:
    """The rows of one query, or NoAnswer with the kind of failure.

    The shared reader's message holds what `sf` printed, which can name a user, a host, an id or a
    token, so none of it goes on from here. Anything else it raises comes from an answer it could
    not take apart.
    """
    try:
        return read(org, query)
    except Exception as exc:  # noqa: BLE001 - see above
        cause = exc.__cause__
        if isinstance(cause, OSError):
            why = "sf is missing or cannot be started"
        elif isinstance(cause, subprocess.TimeoutExpired):
            why = "sf did not answer in time"
        elif isinstance(exc, Untrusted) and cause is None:
            why = "sf refused the read or gave no usable answer"
        else:
            why = "sf's answer cannot be read"
    raise NoAnswer(why)


def _name(kind: str, item: dict) -> str:
    """The name an answer's row gives back for one item, in the case `missing_items` compares."""
    return item[kind].rpartition(".")[2].lower()


def usable(kind: str, items: list[dict], row: object) -> bool:
    """Whether a row holds what its query selected: the Id of a record, or the name of a thing that
    was asked for, and for a flow whether it is active. API names are ASCII: `lower` alone would
    take the Kelvin sign for a k."""
    if not isinstance(row, dict):
        return False
    if kind == "record":
        return isinstance(row.get("Id"), str) and bool(_ID.fullmatch(row["Id"]))
    name = row.get(_ROW_KEY[kind])
    return (isinstance(name, str) and name.isascii() and name.lower() in [_name(kind, item) for item in items]
            and (kind != "flow" or isinstance(row.get("IsActive"), bool)))


def missing_items(kind: str, items: list[dict], rows: list) -> list[str]:
    """What the rows of one query do not show, in words. NoAnswer for a row that cannot be used,
    and for rows that disagree on whether a flow is active."""
    if not all(usable(kind, items, row) for row in rows):
        raise NoAnswer("sf's answer has a row without the values that were asked for")
    if kind == "record":  # any row is the thing
        return [] if rows else [describe(items[0])]
    missing = []
    for item in items:
        mine = [row for row in rows if row[_ROW_KEY[kind]].lower() == _name(kind, item)]
        if not mine:
            missing.append(describe(item))
        elif kind == "flow" and not all(row["IsActive"] for row in mine):
            if any(row["IsActive"] for row in mine):
                raise NoAnswer("sf's answer has rows that disagree on whether a flow is active")
            missing.append(f"{describe(item)} (the flow is there, with no active version)")
    return missing


def read_need(org: str, need: dict, read=read_org) -> tuple[list[str], list[str]]:
    """(what is missing, why a query failed) for one need. Both empty: the need is met."""
    missing, failed = [], []
    for (kind, items), (query, _) in zip(gen.need_steps(need), gen.need_queries(need)):
        try:
            missing += missing_items(kind, items, ask(org, query, read))
        except NoAnswer as exc:
            failed.append(f"{', '.join(map(describe, items))}: {exc}")
    return missing, failed


def check(root: Path, org: str, chosen: list[str], shown: list, needs: dict, read=read_org) -> bool:
    """Print the report for one org. True when every chosen need is present."""
    print(f"Org: {org}\n")
    if chosen:
        try:
            rows = ask(org, "SELECT Id FROM Organization LIMIT 1", read)
            if len(rows) != 1 or not usable("record", [], rows[0]):
                raise NoAnswer("sf's answer does not show an org")
        except NoAnswer as exc:
            raise Unusable(f"cannot read the org given with --target-org: {exc}; check its name "
                           f"and its sign-in") from None
    answers = {need_id: read_need(org, needs[need_id], read) for need_id in chosen}
    unknown = [n for n, (missing, failed) in answers.items() if failed and not missing]
    absent = [n for n, (missing, _) in answers.items() if missing]
    present = [n for n in chosen if n not in unknown and n not in absent]
    brought, why_not = look_up(root, {n: needs[n] for n in absent}) if absent else ({}, "")
    print(f"Present: {', '.join(present) or 'none'}")
    for need_id in absent:
        missing, failed = answers[need_id]
        print(f"\nNot present: {need_id}, {needs[need_id]['title']}")
        for line in [*(f"not found: {item}" for item in missing),
                     *(f"could not tell: {reason}" for reason in failed),
                     *origin_lines(needs[need_id], brought.get(need_id), why_not)]:
            print(f"  {line}")
    for need_id in unknown:
        print(f"\nCould not tell: {need_id}, {needs[need_id]['title']}")
        for reason in answers[need_id][1]:
            print(f"  {reason}")
    groups: dict[str, list[str]] = {group: [] for group in _GROUPS}
    for skill in shown:
        declared = skill.org_needs
        short = [n for n in declared or () if n in absent]
        unsure = [n for n in declared or () if n in unknown]
        group = ("unassessed" if declared is None else "none" if not declared
                 else "absent" if short else "unknown" if unsure else "met")
        because = short or unsure
        groups[group].append(f"{skill.id} ({', '.join(because)})" if because else skill.id)
    if shown:
        print("\nSkills")
        for group, text in _GROUPS.items():
            if groups[group]:
                print(f"  {text}: {', '.join(groups[group])}")
    print("\nAs a user who is not an admin, read \"not present\" as could not tell. A need that is "
          "present shows that the thing exists, not that the skill will work.")
    return not absent and not unknown


def main(argv: list[str] | None = None) -> int:
    parser = OneLineParser(description=__doc__, allow_abbrev=False,
                           formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode, text in (("explain", "what the needs mean and what brings them; reads no org"),
                       ("check", "run the needs' queries against one org")):
        sub = modes.add_parser(mode, help=text, description=text, allow_abbrev=False)
        if mode == "check":
            sub.add_argument("--target-org", action=OneOrg, required=True,
                             help="sf CLI alias or username")
        sub.add_argument("--skill", action="append", default=[], help="a skill's id; repeatable")
        sub.add_argument("--need", action="append", default=[], help="a need's id; repeatable")
        sub.add_argument("--root", type=Path, default=HERE.parent, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        skills, needs = load(args.root)
        for kind, given, known in (("skill", args.skill, skills), ("need", args.need, needs)):
            for name in given:
                if name not in known:
                    raise Unusable(f"no {kind} {name!r}; the {kind}s are: {', '.join(sorted(known))}")
        named = [skills[name] for name in dict.fromkeys(args.skill)]
        every = not args.skill and not args.need
        shown = list(skills.values()) if every else named
        chosen = list(needs) if every else list(dict.fromkeys(
            [*args.need, *(need_id for skill in named for need_id in skill.org_needs or ())]))
        unassessed = [skill.id for skill in named if skill.org_needs is None]
        if args.mode == "explain":
            explain(args.root, chosen, skills, needs)
            for skill in named:
                if not skill.org_needs:
                    print(f"{skill.id}: " + ("has no org_needs key: nobody has assessed it"
                                             if skill.org_needs is None
                                             else 'declares "none": it needs nothing of this kind'))
            return 0
        met = check(args.root, args.target_org, chosen, shown, needs)
        return 0 if met and not unassessed else 1
    except Unusable as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
