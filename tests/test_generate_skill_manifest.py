#!/usr/bin/env python
"""Offline checks for scripts/ai/generate_skill_manifest.py and the `--check` drift gate.

The generator rewrites only what the skill tree can prove (ids, paths, versions,
sub_skills, related_skills) and keeps everything a person wrote. Each group below pins
one half of that contract, on a throwaway tree, so a regression shows up as either lost
hand-written content or an undetected drift.

The second half covers the skill indexes the same script generates: the AGENTS.md skill list
and the router tables in skills/README.md, rendered from each SKILL.md's front-matter
`metadata:` map between marker lines. It pins the rendering, the refusals (which must write
nothing), the bytes outside the markers, and the `--check` drift gate. The section gate
follows: every SKILL.md needs `## Validation Checks`, and an `### Org read-back`
inside it exactly when its metadata sets `writes_org: "true"`. The door metadata and the
Needs line come next. The last groups pin org needs: the `org_needs` key, the registry in
config/org_needs.json (its shape, and that each thing it names comes from where it says),
and the generated file with the line that points to it.

Run: python tests/test_generate_skill_manifest.py   (stdlib only; no org, no network)
"""

import errno
import io
import json
import os
import subprocess
import sys
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "ai"))

import analyze_agent_tooling  # noqa: E402
import generate_skill_manifest as gen  # noqa: E402
import skill_manifest  # noqa: E402
from _harness import Harness  # noqa: E402

HEADER = """# a comment above everything
manifest_version: 2

foundations:
  name: rlm-base-dev
  repo_url: https://example.test/org/repo
  # Skills that Foundations holds canonically.
  skills:
"""
FOOTER = """
  # CCI tasks that Foundations exposes
  cci_tasks:
    - id: validate_setup
      class_path: tasks.rlm_validate_setup.ValidateSetup

pmos:
  name: pmos-revenue-cloud
"""

ALPHA = """    - id: alpha
      path: skills/alpha/SKILL.md
      purpose: "Alpha, hand-written"
      consumed_by_pmos: [spec]
      sub_skills:
        - skills/alpha/zeta.md
        - docs/references/shared.md
        - skills/alpha/gone.md
      tooling:
        # a comment the generator must keep
        - scripts/alpha.py
      caveats:
        - "kept as written"
"""
BETA = """    - id: "beta"
      path: skills/wrong/SKILL.md  # a note on path that must survive the rewrite
      purpose: "Beta"
      consumed_by_pmos: []
      provenance: hand-authored
      auto_generated_subfiles:
        - skills/beta/generated.md
"""
STALE = """    - id: stale
      path: skills/stale/SKILL.md
      purpose: "No folder any more"
      consumed_by_pmos: []
"""

DOOR_META = 'metadata:\n  min_door: "knowledge"\n  full_doors: "knowledge"\n'
CHECKS = "\n## Validation Checks\n\n- `python tests/x.py` passes.\n"


def write(root, rel, text="x\n"):
    path = Path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def tree(root, entries, alpha_version='  version: "1.2.3"\n'):
    """A throwaway skill tree. alpha is consumed by PMOS, so its metadata carries a version."""
    write(root, ".claude/skill-manifest.yml", HEADER + "\n".join(entries) + FOOTER)
    meta = '\nmetadata:\n  area: "builds"\n  title: "{}"\n  router: "Do {}"\n  min_door: "knowledge"\n  full_doors: "knowledge"\n'
    write(root, "skills/alpha/SKILL.md", "---\nname: alpha\ndescription: Alpha."
          + meta.format("Alpha", "alpha") + alpha_version + "---\n\n# Alpha\n" + CHECKS)
    for name in ("zeta.md", "alpha-notes.md", "deep/nested.md"):
        write(root, f"skills/alpha/{name}")
    write(root, "skills/beta/SKILL.md",
          "---\nname: beta\ndescription: Beta." + meta.format("Beta", "beta")
          + "---\n\n# Beta\n" + CHECKS)
    write(root, "skills/beta/generated.md")
    write(root, "skills/beta/guide.md")
    write(root, "skills/delta/SKILL.md",
          "---\nname: delta\ndescription: >-\n  Delta does \"quoted\" things\n"
          "  across two lines. Use when testing." + meta.format("Delta", "delta")
          + "---\n\n# Delta\n" + CHECKS)
    write(root, "skills/delta/ref/one.md")
    markers = f"{gen.BEGIN}\n{gen.END}\n"
    write(root, "skills/README.md", "## Skill Router\n\n" + markers)
    write(root, "AGENTS.md", "## AI Agent Skill Index\n\n" + markers)


def entry_of(text, skill_id):
    lines = text.split("\n")
    start = next(i for i, line in enumerate(lines)
                 if line in (f"    - id: {skill_id}", f'    - id: "{skill_id}"'))
    end = start + 1
    while end < len(lines) and lines[end].startswith("      "):
        end += 1
    return lines[start:end]


def test_generated_fields():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        result = gen.render(text, Path(root))
        alpha = entry_of(result.text, "alpha")
        subs = [line.strip()[2:] for line in alpha if line.startswith("        - skills")
                or line.startswith("        - docs")]
        check("listed sub-files keep their order; new ones follow in path order",
              subs == ["skills/alpha/zeta.md", "docs/references/shared.md",
                       "skills/alpha/alpha-notes.md",
                       "skills/alpha/deep/nested.md"], subs)
        check("a listed file inside the folder that no longer exists is dropped",
              "skills/alpha/gone.md" not in result.text, alpha)
        check("a listed file outside the folder is kept: no scan can find it",
              "        - docs/references/shared.md" in alpha, alpha)
        beta = entry_of(result.text, "beta")
        check("a wrong path is rewritten to the folder's SKILL.md",
              any(line.startswith("      path: skills/beta/SKILL.md") for line in beta), beta)
        check("a quoted id is read as its value, and a comment on path survives",
              "      path: skills/beta/SKILL.md  # a note on path that must survive "
              "the rewrite" in beta, beta)
        check("a new sub_skills list goes after consumed_by_pmos",
              beta.index("      sub_skills:") == beta.index("      consumed_by_pmos: []") + 1, beta)
        check("files listed as auto_generated_subfiles are not repeated in sub_skills",
              beta.count("        - skills/beta/generated.md") == 1, beta)
        check("the router README beside the skill folders is not a skill",
              "id: README" not in result.text and "README.md" not in "".join(alpha + beta),
              result.text)
        check("both edited entries are reported as changed",
              result.changed_ids == ["alpha", "beta"], result.changed_ids)


def test_hand_written_content_survives():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        out = gen.render(text, Path(root)).text
        for kept in ('      purpose: "Alpha, hand-written"', "      consumed_by_pmos: [spec]",
                     "        # a comment the generator must keep", '        - "kept as written"',
                     "      provenance: hand-authored"):
            check(f"kept verbatim: {kept.strip()}", kept in out, out)
        head, tail = text.split("  skills:\n")[0], text.split("\n  # CCI tasks")[1]
        check("everything before the skill list is untouched", out.startswith(head), out[:200])
        check("everything after the skill list is untouched", out.endswith(tail), out[-200:])
        check("a second run changes nothing", gen.render(out, Path(root)).text == out)


def test_new_skill_entry():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        result = gen.render(text, Path(root))
        delta = entry_of(result.text, "delta")
        check("a skill folder with no entry gets one", result.added_ids == ["delta"],
              result.added_ids)
        check("the new entry reads id, path, min_door, full_doors, purpose, consumed_by_pmos, "
              "sub_skills",
              [line.split(":")[0].strip(" -") for line in delta if not line.startswith("        ")]
              == ["id", "path", "min_door", "full_doors", "purpose", "consumed_by_pmos",
                  "sub_skills"], delta)
        purpose = next(line for line in delta if line.startswith("      purpose:"))
        check("its purpose is the front-matter description on one line, quotes escaped",
              gen._scalar(purpose.split(":", 1)[1])
              == 'Delta does "quoted" things across two lines. Use when testing.', purpose)
        check("the new entry is separated from the one before it by a blank line",
              "\n\n    - id: delta" in result.text, result.text)
        parsed = skill_manifest._load_manifest_minimal(result.text)
        check("the result still parses, with every skill in it",
              [s["id"] for s in parsed["foundations"]["skills"]] == ["alpha", "beta", "delta"],
              parsed["foundations"]["skills"])
        check("the no-PyYAML fallback reads the generated purpose exactly",
              parsed["foundations"]["skills"][2]["purpose"]
              == 'Delta does "quoted" things across two lines. Use when testing.',
              parsed["foundations"]["skills"][2])


def test_what_needs_a_person():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, STALE])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        result = gen.render(text, Path(root))
        check("an entry whose folder is gone is reported", any(
            "stale" in p and "remove the entry by hand" in p for p in result.problems),
            result.problems)
        check("and left in place, hand-written fields and all",
              entry_of(result.text, "stale") == entry_of(text, "stale"), result.text)

    with TemporaryDirectory() as root:
        commented = ALPHA.replace("        - docs/references/shared.md\n",
                                  "        # why shared.md is listed\n"
                                  "        - docs/references/shared.md\n")
        tree(root, [commented, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        result = gen.render(text, Path(root))
        check("a comment inside sub_skills stops the rewrite of that entry",
              entry_of(result.text, "alpha") == entry_of(text, "alpha")
              and any("alpha" in p for p in result.problems), result.problems)


def test_shapes_it_will_not_guess_at():
    """Each of these used to be read as part of a neighbouring entry (review on todo 132)."""
    shapes = {
        "a comment between entries": ALPHA + "  # -- section --\n" + BETA,
        "an entry that does not start with id": ALPHA + BETA.replace(
            '    - id: "beta"\n      path: skills/wrong/SKILL.md',
            '    - path: skills/wrong/SKILL.md\n      id: beta'),
        "list items at the key's own indent": ALPHA + BETA.replace(
            "        - skills/beta/generated.md", "      - skills/beta/generated.md"),
        "a path on the next line": ALPHA + BETA.replace(
            "      path: skills/wrong/SKILL.md", "      path:\n        skills/beta/SKILL.md"),
    }
    for label, body in shapes.items():
        with TemporaryDirectory() as root:
            tree(root, [body])
            text = Path(root, ".claude/skill-manifest.yml").read_text()
            result = gen.render(text, Path(root))
            check(f"{label}: the file is left alone and the line is named",
                  result.text == text and any("outside the shape" in p for p in result.problems),
                  result.problems)


def test_what_the_rewrite_keeps():
    with TemporaryDirectory() as root:
        inline = ALPHA.replace("""      sub_skills:
        - skills/alpha/zeta.md
        - docs/references/shared.md
        - skills/alpha/gone.md
""", "      sub_skills:  # why these\n        - skills/alpha/data.json\n")
        tree(root, [inline, BETA.replace("      provenance:", "      sub_skills: []  # none on purpose\n"
                                         "      provenance:")])
        write(root, "skills/alpha/data.json", "{}\n")
        (Path(root) / "skills/beta/guide.md").unlink()
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        out = gen.render(text, Path(root)).text
        alpha = entry_of(out, "alpha")
        check("a comment on the sub_skills line stays on the regenerated field",
              "      sub_skills:  # why these" in alpha, alpha)
        check("a listed in-folder file that is not markdown but exists is kept",
              "        - skills/alpha/data.json" in alpha, alpha)
        beta = entry_of(out, "beta")
        check("an empty list with a comment stays, comment and all",
              "      sub_skills: []  # none on purpose" in beta, beta)


def test_values_it_will_not_write_unquoted():
    with TemporaryDirectory() as root:
        inline = ALPHA.replace("""      sub_skills:
        - skills/alpha/zeta.md
        - docs/references/shared.md
        - skills/alpha/gone.md
""", "      sub_skills: ['docs/references/shared,guide #1.md']\n")
        tree(root, [inline, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        result = gen.render(text, Path(root))
        check("a non-empty inline list is left as written and reported",
              entry_of(result.text, "alpha") == entry_of(text, "alpha")
              and any("block list" in p for p in result.problems), result.problems)

    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        write(root, "skills/beta/shared: guide.md")
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        result = gen.render(text, Path(root))
        check("a new file whose name would need quoting is refused, not written bare",
              "shared: guide.md" not in result.text
              and any("would need quoting" in p for p in result.problems), result.problems)

    with TemporaryDirectory() as root:
        quoted_path = BETA.replace("      path: skills/wrong/SKILL.md  # a note",
                                   "      path: 'skills/beta/SKILL.md'  # a note")
        tree(root, [ALPHA, quoted_path])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        beta = entry_of(gen.render(text, Path(root)).text, "beta")
        check("a correct quoted path is left alone",
              "      path: 'skills/beta/SKILL.md'  # a note on path that must survive "
              "the rewrite" in beta, beta)

    for name in ("true", "123", "no"):
        with TemporaryDirectory() as root:
            tree(root, [ALPHA, BETA])
            write(root, f"skills/{name}/SKILL.md",
                  f"---\nname: {name}\ndescription: A skill named {name}.\n"
                  + DOOR_META + "---\n")
            out = gen.render(Path(root, ".claude/skill-manifest.yml").read_text(), Path(root)).text
            ids = [s["id"] for s in skill_manifest._load_manifest_minimal(out)["foundations"]["skills"]]
            check(f"a skill named {name} is written with a quoted id and read back as a string",
                  f"    - id: '{name}'" in out and name in ids, ids)


def test_git_decides_what_is_in_the_folder():
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        write(root, "skills/alpha/node_modules/pkg/README.md")
        subprocess.run(["git", "init", "-q", root], check=True, env=env)
        # The throwaway repo's own exclude file, which git applies like an ignore file.
        write(root, os.path.join(".git", "info", "exclude"), "node_modules/\n")
        out = gen.render(Path(root, ".claude/skill-manifest.yml").read_text(), Path(root)).text
        check("a gitignored .md is not listed", "node_modules" not in out, entry_of(out, "alpha"))
        check("an untracked file that is not ignored is listed: it is about to be committed",
              "        - skills/alpha/alpha-notes.md" in entry_of(out, "alpha"),
              entry_of(out, "alpha"))


def test_no_entry_without_a_usable_purpose():
    cases = {
        "no description": "---\nname: gamma\n---\n",
        "an escape this script does not decode": '---\nname: gamma\ndescription: "a \\x41 b"\n---\n',
        "both quote kinds": "---\nname: gamma\ndescription: It's \"both\"\n---\n",
    }
    for label, front in cases.items():
        with TemporaryDirectory() as root:
            tree(root, [ALPHA, BETA])
            write(root, "skills/gamma/SKILL.md", front)
            text = Path(root, ".claude/skill-manifest.yml").read_text()
            result = gen.render(text, Path(root))
            again = gen.render(result.text, Path(root))
            check(f"{label}: no entry and no blank purpose is written, and the problem persists",
                  "id: gamma" not in result.text and "purpose: ''" not in result.text
                  and any("gamma" in p for p in result.problems)
                  and any("gamma" in p for p in again.problems), result.problems)

    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        write(root, "skills/gamma/SKILL.md",
              "---\nname: gamma\ndescription: A new skill.\n" + DOOR_META + "---\n")
        write(root, "skills/gamma/quick start.md")
        try:
            result = gen.render(Path(root, ".claude/skill-manifest.yml").read_text(), Path(root))
        except ValueError as exc:
            check("a new skill with an unquotable file name is reported, not raised", False, exc)
        else:
            check("a new skill with an unquotable file name is reported, not raised, and the "
                  "other entries are still regenerated",
                  "id: gamma" not in result.text
                  and any("gamma" in p and "would need quoting" in p for p in result.problems)
                  and any(line.startswith("      path: skills/beta/SKILL.md")
                          for line in entry_of(result.text, "beta")),
                  result.problems)


def test_quoting():
    for value in ("plain", 'has "double"', r"C:\temp \d+", "it's"):
        quoted = gen._quote(value)
        parsed = skill_manifest._load_manifest_minimal(f"k: {quoted}\n").get("k")
        check(f"_quote reads back the same without PyYAML: {value!r}", parsed == value, quoted)
    check("both quote kinds have no safe form", gen._quote("it's \"x\"") is None)


def test_descriptions():
    with TemporaryDirectory() as root:
        cases = {
            "plain": ("description: A plain one.\n", "A plain one."),
            "quoted": ("description: 'It''s quoted'\n", "It's quoted"),
            "literal": ("description: |\n  Line one\n  line two\n", "Line one line two"),
            "missing": ("name: x\n", None),
            "continued": ("description: Use this skill when\n  you need it.\n",
                          "Use this skill when you need it."),
            "escaped": ('description: "caf\\u00e9 \\"menu\\""\n', 'café "menu"'),
            # An indented `---` is the block's text, not the end of the front matter.
            "indented rule": ("description: >\n  Before\n  ---\n  after.\n",
                              "Before --- after."),
        }
        for name, (front, want) in cases.items():
            write(root, f"{name}.md", f"---\n{front}---\nbody\n")
            got = gen.description(Path(root, f"{name}.md"))
            check(f"description(): {name}", got == want, got)


def test_check_gate():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        manifest_path = Path(root, ".claude/skill-manifest.yml")

        class Resolved:
            path = Path(root)

        def gate():
            manifest = {"_manifest_path": str(manifest_path),
                        "foundations": {"_resolved": Resolved()}}
            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = skill_manifest._audit_generated(manifest)
            return ok, buf.getvalue()

        ok, out = gate()
        check("--check fails while the skill list is out of date",
              ok is False and "out of date" in out and "generate_skill_manifest.py" in out, out)
        manifest_path.write_text(gen.render(manifest_path.read_text(), Path(root)).text)
        ok, out = gate()
        check("--check still fails while the skill indexes are out of date",
              ok is False and "skill index in AGENTS.md is out of date" in out, out)
        with redirect_stdout(io.StringIO()):
            gen.main(["--root", root])
        ok, out = gate()
        check("--check passes once the list and indexes are regenerated", ok is True, out)
        write(root, "skills/beta/new-guide.md")
        ok, out = gate()
        check("a sub-file added without regenerating fails it again",
              ok is False and "beta" in out, out)


def test_version():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        write(root, "skills/delta/SKILL.md", "---\nname: delta\ndescription: Delta.\n"
              'metadata:\n  area: "builds"\n  title: "Delta"\n  router: "Do delta"\n  min_door: "knowledge"\n  full_doors: "knowledge"\n'
              '  version: "0.1.0"\n---\n')
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        out = gen.render(text, Path(root)).text
        alpha = entry_of(out, "alpha")
        check("a consumed skill's metadata version is written right after path",
              alpha[1].startswith("      path:") and alpha[2] == '      version: "1.2.3"', alpha)
        check("a skill without a version gets no version field",
              not any("version:" in line for line in entry_of(out, "beta")), entry_of(out, "beta"))
        check("a version is copied for a skill PMOS does not consume too",
              entry_of(out, "delta")[2] == '      version: "0.1.0"', entry_of(out, "delta"))
        skills = skill_manifest._load_manifest_minimal(out)["foundations"]["skills"]
        check("the version reads back as a string without PyYAML",
              skills[0]["version"] == "1.2.3", skills[0])
        check("a second run changes nothing", gen.render(out, Path(root)).text == out)

    with TemporaryDirectory() as root:
        misplaced = ALPHA.replace("      consumed_by_pmos: [spec]\n", "      consumed_by_pmos: [spec]\n"
                                  '      version: "0.9.0"  # first consumed release\n')
        stale = BETA.replace("      provenance:", '      version: "2.0.0"\n      provenance:')
        tree(root, [misplaced, stale])
        out = gen.render(Path(root, ".claude/skill-manifest.yml").read_text(), Path(root)).text
        alpha = entry_of(out, "alpha")
        check("an existing version moves after path, takes the metadata value, keeps its comment",
              alpha[2] == '      version: "1.2.3"  # first consumed release'
              and sum("version:" in line for line in alpha) == 1, alpha)
        check("a version is removed from an entry whose skill no longer has one",
              not any("version:" in line for line in entry_of(out, "beta")), entry_of(out, "beta"))

    cases = {
        "a consumed skill with no version": ("", "needs a version"),
        "a two-part version": ('  version: "1.0"\n', "MAJOR.MINOR.PATCH"),
        "a version with a leading zero": ('  version: "1.02.0"\n', "MAJOR.MINOR.PATCH"),
        "a version with a suffix": ('  version: "1.0.0-rc1"\n', "MAJOR.MINOR.PATCH"),
    }
    for label, (version, reason) in cases.items():
        with TemporaryDirectory() as root:
            tree(root, [ALPHA, BETA], alpha_version=version)
            manifest_path = Path(root, ".claude/skill-manifest.yml")
            text = manifest_path.read_text()
            result = gen.render(text, Path(root))
            check(f"{label}: reported, and the entry is left as written",
                  entry_of(result.text, "alpha") == entry_of(text, "alpha")
                  and any(p.startswith("alpha:") and reason in p for p in result.problems),
                  result.problems)

            class Resolved:
                path = Path(root)

            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = skill_manifest._audit_generated(
                    {"_manifest_path": str(manifest_path), "foundations": {"_resolved": Resolved()}})
            check(f"{label}: skill_manifest.py --check fails", ok is False and reason in buf.getvalue(),
                  buf.getvalue())


# --- related_skills -----------------------------------------------------------------

ALPHA_FRONT = ("---\nname: alpha\ndescription: Alpha.\nmetadata:\n  area: \"builds\"\n"
               "  title: \"Alpha\"\n  router: \"Do alpha\"\n  min_door: \"knowledge\"\n"
               "  full_doors: \"knowledge\"\n  version: \"1.2.3\"\n---\n\n# Alpha\n\n")

#: label -> (SKILL.md body, the related skills expected). The tree has skills alpha (the
#: one linking), beta, delta, gamma and epsilon, and a folder `shared/` with no SKILL.md.
LINK_CASES = {
    "a relative link to another SKILL.md counts": ("[b](../beta/SKILL.md)", ["beta"]),
    "a deeper path with a #fragment counts": ("See [one](../delta/ref/one.md#part).", ["delta"]),
    "a link to the folder itself counts": ("[g](../gamma/)", ["gamma"]),
    "a reference-style definition counts": (
        'Read [g][ref].\n\n[ref]: ../gamma/SKILL.md "Gamma"', ["gamma"]),
    "a URL is skipped, even one with a relative-looking path": (
        "[u](https://example.com/skills/beta/SKILL.md) [v](https:../beta/SKILL.md)", []),
    "an absolute path is skipped": ("[a](/skills/beta/SKILL.md)", []),
    "a link in a ``` fence is skipped": ("```md\n[b](../beta/SKILL.md)\n```", []),
    "a link in a ~~~ fence is skipped, a ``` inside it included": (
        "~~~\n```\n[b](../beta/SKILL.md)\n~~~", []),
    "a link after a closed fence counts": (
        "```\nx\n```\n[g](../gamma/SKILL.md)", ["gamma"]),
    "a link inside a code span is skipped": ("`[b](../beta/SKILL.md)`", []),
    "a link in a four-backtick fence is skipped, a ``` line inside it included": (
        "````md\n```\n[b](../beta/SKILL.md)\n```\n````", []),
    "a link in a fence inside a blockquote is skipped": (
        "> ```\n> [b](../beta/SKILL.md)\n> ```", []),
    "a link in a code span over two lines is skipped": (
        "`one\n[b](../beta/SKILL.md) two`", []),
    "a link in an indented code block is skipped": ("Text.\n\n    [b](../beta/SKILL.md)", []),
    "a link in an HTML comment is skipped": ("<!-- [b](../beta/SKILL.md) -->", []),
    "a destination on the line after the label counts": ("[g](\n../gamma/SKILL.md)", ["gamma"]),
    "a bare or code-span mention is not a link": ("Use `beta` or beta.", []),
    "a self-link is skipped": ("[me](SKILL.md) and [z](../alpha/zeta.md#x)", []),
    "a folder without a SKILL.md is skipped": ("[n](../shared/notes.md)", []),
    "a link to a missing skill is skipped": ("[m](../missing/SKILL.md)", []),
    "the router README beside the skills is skipped": ("[r](../README.md)", []),
    "ids are sorted and deduplicated": (
        "[g](../gamma/SKILL.md) [b](../beta/SKILL.md) [b2](<../beta/SKILL.md#x>)",
        ["beta", "gamma"]),
}


def links_tree(root, alpha_skill_md=None):
    tree(root, [ALPHA, BETA])
    meta = '\nmetadata:\n  area: "builds"\n  title: "{0}"\n  router: "Do {0}"\n  min_door: "knowledge"\n  full_doors: "knowledge"\n'
    for name in ("gamma", "epsilon"):
        write(root, f"skills/{name}/SKILL.md",
              f"---\nname: {name}\ndescription: {name}." + meta.format(name)
              + f"---\n\n# {name}\n" + CHECKS)
    write(root, "skills/shared/notes.md")
    if alpha_skill_md is not None:
        write(root, "skills/alpha/SKILL.md", alpha_skill_md + CHECKS)


def related(root, skill_id="alpha"):
    listed = gen._listed_files(Path(root))
    return gen.related_skills(Path(root), skill_id,
                              gen._folder_files(Path(root), skill_id, set(), listed), listed)


def test_listed_files_compares_the_top_as_git_names_it():
    with TemporaryDirectory() as holder:
        parent = Path(holder, "repo ")
        write(parent, "skills/alpha/SKILL.md")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q", str(parent)], check=True, env=env)
        got = gen._listed_files(parent)
        check("a checkout named with a trailing space is its own top", got == {"skills/alpha/SKILL.md"}, got)
        inner = Path(parent, "copy")
        write(inner, "skills/alpha/SKILL.md")
        os.symlink(inner, Path(holder, "repo"))  # what trimming the top's name would name
        got = gen._listed_files(inner)
        check("a sibling link does not make a folder inside it a top", got is None, got)


def test_related_skills_links():
    for label, (body, expected) in LINK_CASES.items():
        with TemporaryDirectory() as root:
            links_tree(root, ALPHA_FRONT + body + "\n")
            got = related(root)
            check(label, got == expected, got)

    with TemporaryDirectory() as root:
        links_tree(root, "---\nname: alpha\ndescription: \"[b](../beta/SKILL.md)\"\n---\n")
        check("front matter is not read", related(root) == [], related(root))

    with TemporaryDirectory() as root:
        links_tree(root)
        write(root, "skills/alpha/deep/nested.md", "[e](../../epsilon/SKILL.md)\n")
        check("a sub-file's link counts, resolved against the sub-file's own folder",
              related(root) == ["epsilon"], related(root))


def test_related_skills_field():
    with TemporaryDirectory() as root:
        links_tree(root, ALPHA_FRONT + "[g](../gamma/SKILL.md) [b](../beta/SKILL.md)\n")
        manifest = Path(root, ".claude/skill-manifest.yml")
        out = gen.render(manifest.read_text(), Path(root)).text
        alpha = entry_of(out, "alpha")
        at = alpha.index("      related_skills:")
        check("related_skills follows the sub_skills items, before the hand-written fields",
              alpha[at - 1] == "        - skills/alpha/deep/nested.md"
              and alpha[at + 1:at + 4] == ["        - beta", "        - gamma", "      tooling:"],
              alpha)
        check("an entry whose files link to no skill gets no related_skills field",
              not any("related_skills" in line for line in entry_of(out, "beta")),
              entry_of(out, "beta"))
        parsed = skill_manifest._load_manifest_minimal(out)
        check("the manifest parser reads the generated list",
              parsed["foundations"]["skills"][0].get("related_skills") == ["beta", "gamma"],
              parsed["foundations"]["skills"][0])
        check("a second run changes nothing", gen.render(out, Path(root)).text == out)

        edited = out.replace("      related_skills:\n        - beta\n        - gamma\n",
                             "      related_skills:  # a hand note\n        - gamma\n"
                             "        - zeta\n", 1)
        check("a hand-edited list is rewritten whole, comment and all",
              edited != out and gen.render(edited, Path(root)).text == out)
        moved = out.replace("      related_skills:\n        - beta\n        - gamma\n", "", 1)
        moved = moved.replace('        - "kept as written"\n',
                              '        - "kept as written"\n      related_skills:\n'
                              '        - beta\n', 1)
        check("a list written in another place goes back after sub_skills",
              gen.render(moved, Path(root)).text == out)

        write(root, "skills/alpha/SKILL.md", ALPHA_FRONT + "No links now.\n" + CHECKS)
        gone = gen.render(out, Path(root)).text
        check("a list that becomes empty is removed",
              not any("related_skills" in line for line in entry_of(gone, "alpha")),
              entry_of(gone, "alpha"))


def test_related_skills_check_gate():
    with TemporaryDirectory() as root:
        links_tree(root, ALPHA_FRONT + "[b](../beta/SKILL.md)\n")
        with redirect_stdout(io.StringIO()):
            gen.main(["--root", root])
        manifest = Path(root, ".claude/skill-manifest.yml")
        generated = manifest.read_text()
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = gen.main(["--check", "--root", root])
        check("--check passes on the generated manifest", code == 0, buf.getvalue())
        manifest.write_text(generated.replace("        - beta\n", "        - gamma\n", 1))
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = gen.main(["--check", "--root", root])
        check("--check reports a hand edit to related_skills as drift",
              code == 1 and "-        - gamma" in buf.getvalue()
              and "+        - beta" in buf.getvalue(), buf.getvalue())
        manifest.write_text(generated)
        write(root, "skills/beta/guide.md", "[g](../gamma/SKILL.md)\n")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = gen.main(["--check", "--root", root])
        check("--check reports a new link that was never regenerated",
              code == 1 and "beta" in buf.getvalue(), buf.getvalue())


# --- The skill indexes ---------------------------------------------------------------

INDEX_MANIFEST = """foundations:
  name: rlm-base-dev
  repo_url: https://example.test/org/repo
  skills:
"""
AGENTS_HEAD = "# Guide\r\n\r\n## AI Agent Skill Index\n\nEvery top-level skill, by area:\n\n"
AGENTS_TAIL = "\n\nEach skill has **Quick Rules**.\n\n### Script Reference\n\n| a | b |\n"
ROUTER_HEAD = "# Skills\n\n## Skill Router\n\n"
ROUTER_TAIL = "\n\n## Help Area to Owning Skill\n\n| x |\n"

#: id -> metadata lines (already indented). Two areas are left empty on purpose.
INDEX_SKILLS = {
    "kappa": ['area: "knowledge"', 'title: "Kappa Docs"', 'router: "Read the docs"'],
    "zed": ['area: "configuration"', 'title: "alpha thing"',
            'router: "Pick a or b | c"', 'index_note: "notes: `zed/notes.md`"'],
    "aaa": ['area: "configuration"', "title: 'Beta Thing'", "router: It's plain"],
    "tool": ['area: "integrations"', 'title: "Tracker"', 'router: "Track \\"work\\" \\\\ items"'],
}


def index_write(root, rel, text):
    path = Path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def index_read(root, rel):
    with open(Path(root, rel), encoding="utf-8", newline="") as handle:
        return handle.read()


def index_skill(root, skill_id, meta_lines, body=None):
    if not any(line.startswith("min_door:") for line in meta_lines):
        meta_lines = [*meta_lines, 'min_door: "knowledge"']
    if not any(line.startswith("full_doors:") for line in meta_lines):
        meta_lines = [*meta_lines, 'full_doors: "knowledge"']
    meta = "".join(f"  {line}\n" for line in meta_lines)
    body = CHECKS if body is None else body
    index_write(root, f"skills/{skill_id}/SKILL.md",
          f"---\nname: {skill_id}\ndescription: The {skill_id} skill.\nmetadata:\n{meta}---\n\n# X\n"
          + body)


def index_tree(root, skills=None, agents_region="", router_region=""):
    index_write(root, ".claude/skill-manifest.yml", INDEX_MANIFEST)
    for skill_id, meta in (INDEX_SKILLS if skills is None else skills).items():
        index_skill(root, skill_id, meta)
    index_write(root, "skills/zed/notes.md", "notes\n")
    index_write(root, "AGENTS.md", f"{AGENTS_HEAD}{gen.BEGIN}\n{agents_region}{gen.END}{AGENTS_TAIL}")
    index_write(root, "skills/README.md",
          f"{ROUTER_HEAD}{gen.BEGIN}\n{router_region}{gen.END}{ROUTER_TAIL}")


def index_run(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = gen.main([*argv])
    return code, buf.getvalue()


def test_router_rendering():
    with TemporaryDirectory() as root:
        index_tree(root)
        result = gen.render_indexes(Path(root))
        check("no problems on a complete tree", not result.problems, result.problems)
        router = result.files[gen.ROUTER][1]
        region = router[len(ROUTER_HEAD):-len(ROUTER_TAIL)]
        want = "\n".join([
            gen.BEGIN,
            "",
            "[Knowledge and APIs](#knowledge-and-apis) ·",
            "[Configuration and pricing](#product-configuration-and-pricing) ·",
            "[Optional integrations](#optional-maintainer-integrations)",
            "",
            "### Knowledge and APIs",
            "",
            "| I need to... | Skill | Needs | Entry Point |",
            "|-------------|-------|-------|-------------|",
            "| Read the docs | Kappa Docs | knowledge | [kappa/SKILL.md](kappa/SKILL.md) |",
            "",
            "### Product configuration and pricing",
            "",
            "| I need to... | Skill | Needs | Entry Point |",
            "|-------------|-------|-------|-------------|",
            "| Pick a or b \\| c | alpha thing | knowledge | [zed/SKILL.md](zed/SKILL.md) |",
            "| It's plain | Beta Thing | knowledge | [aaa/SKILL.md](aaa/SKILL.md) |",
            "",
            "### Optional maintainer integrations",
            "",
            *gen.AREA_INTROS["integrations"],
            "",
            "| I need to... | Skill | Needs | Entry Point |",
            "|-------------|-------|-------|-------------|",
            '| Track "work" \\ items | Tracker | knowledge | [tool/SKILL.md](tool/SKILL.md) |',
            "",
            gen.END,
        ])
        check("router region: nav, areas in table order, empty areas left out, sort by title "
              "ignoring case, intro before its table, | escaped, quotes decoded",
              region == want, region)


def test_agents_rendering():
    with TemporaryDirectory() as root:
        index_tree(root)
        agents = gen.render_indexes(Path(root)).files[gen.AGENTS_INDEX][1]
        region = agents[len(AGENTS_HEAD):-len(AGENTS_TAIL)]
        want = "\n".join([
            gen.BEGIN,
            "",
            "- **Knowledge and APIs:** `kappa`",
            "- **Configuration and pricing:** `aaa`, `zed` (notes: `zed/notes.md`)",
            "- **Maintainer integrations:** `tool`",
            "",
            gen.END,
        ])
        check("AGENTS.md region: one line per area, id order, index_note after the id",
              region == want, region)


def test_outside_markers_and_idempotence():
    with TemporaryDirectory() as root:
        index_tree(root, agents_region="- stale hand-written list\n", router_region="old\n\n\n")
        code, out = index_run("--root", root)
        check("a write run exits 0 and reports both indexes",
              code == 0 and "AGENTS.md: skill index updated" in out
              and "skills/README.md: skill index updated" in out, out)
        agents, router = index_read(root, "AGENTS.md"), index_read(root, "skills/README.md")
        check("AGENTS.md bytes outside the markers are kept, CRLF lines included",
              agents.startswith(AGENTS_HEAD + gen.BEGIN + "\n")
              and agents.endswith(gen.END + AGENTS_TAIL) and "stale" not in agents, agents)
        check("router bytes outside the markers are kept",
              router.startswith(ROUTER_HEAD + gen.BEGIN + "\n")
              and router.endswith(gen.END + ROUTER_TAIL) and "old" not in router, router)
        code, out = index_run("--root", root)
        check("a second run changes nothing",
              code == 0 and index_read(root, "AGENTS.md") == agents
              and index_read(root, "skills/README.md") == router and "current" in out, out)
        code, out = index_run("--check", "--root", root)
        check("--check passes on a current tree", code == 0, out)


def test_check_reports_drift():
    with TemporaryDirectory() as root:
        index_tree(root)
        index_run("--root", root)
        index_skill(root, "newbie", ['area: "knowledge"', 'title: "Newbie"', 'router: "Be new"'])
        before = index_read(root, "AGENTS.md"), index_read(root, "skills/README.md")
        code, out = index_run("--check", "--root", root)
        check("--check exits 1 when a skill is added without regenerating",
              code == 1 and "AGENTS.md: skill index is out of date" in out
              and "skills/README.md: skill index is out of date" in out, out)
        check("--check prints a diff of each index and writes nothing",
              "+- **Knowledge and APIs:** `kappa`, `newbie`" in out
              and "+| Be new | Newbie | knowledge | [newbie/SKILL.md](newbie/SKILL.md) |" in out
              and (index_read(root, "AGENTS.md"), index_read(root, "skills/README.md")) == before, out)
        index_skill(root, "newbie", ['area: "knowledge"', 'title: "Newbie"', 'router: "Be newer"'])
        index_run("--root", root)
        check("an edited router value lands on regeneration",
              "| Be newer | Newbie | knowledge |" in index_read(root, "skills/README.md"))


def test_refusals_write_nothing():
    cases = {
        "missing area": ['title: "T"', 'router: "R"'],
        "missing title": ['area: "knowledge"', 'router: "R"'],
        "missing router": ['area: "knowledge"', 'title: "T"'],
        "unknown area": ['area: "pricing"', 'title: "T"', 'router: "R"'],
        "an escape that is not JSON": ['area: "knowledge"', 'title: "a \\x41"', 'router: "R"'],
        "a comment after a quoted value": ['area: "knowledge"  # why', 'title: "T"', 'router: "R"'],
        "a plain value YAML reads as an alias": ['area: "knowledge"', 'title: "T"',
                                                 "router: **bold** text"],
        "a plain value holding `: `": ['area: "knowledge"', 'title: "T"', "router: a: b"],
        "a value on two lines": ['area: "knowledge"', 'title: "T"', 'router: "R',
                                 '  continued"'],
        "a nested key": ['area: "knowledge"', 'title: "T"', 'router: "R"', "  deep: x"],
    }
    for label, meta in cases.items():
        with TemporaryDirectory() as root:
            index_tree(root)
            index_skill(root, "bad", meta)
            before = {rel: index_read(root, rel) for rel in
                      ("AGENTS.md", "skills/README.md", ".claude/skill-manifest.yml")}
            code, out = index_run("--root", root)
            after = {rel: index_read(root, rel) for rel in before}
            check(f"{label}: refused, naming the file, and nothing is written",
                  code == 1 and "skills/bad/SKILL.md" in out and after == before, out)

    with TemporaryDirectory() as root:
        index_tree(root)
        index_write(root, "skills/none/SKILL.md", "---\nname: none\ndescription: D.\n---\n")
        result = gen.render_indexes(Path(root))
        check("a SKILL.md with no metadata map is told what to add",
              any("none/SKILL.md" in p and "add area, title, router" in p
                  for p in result.problems), result.problems)
        check("with a problem, render_indexes offers no new text for either index or any skill",
              {gen.AGENTS_INDEX, gen.ROUTER} <= set(result.files)
              and all(old == new for old, new in result.files.values()),
              list(result.files))


def test_marker_refusals():
    shapes = {
        "no BEGIN": lambda text: text.replace(gen.BEGIN + "\n", ""),
        "no END": lambda text: text.replace(gen.END, ""),
        "BEGIN twice": lambda text: text.replace(gen.BEGIN, gen.BEGIN + "\n" + gen.BEGIN),
        "END before BEGIN": lambda text: text.replace(gen.BEGIN, "@@").replace(
            gen.END, gen.BEGIN).replace("@@", gen.END),
    }
    for label, mangle in shapes.items():
        for rel in ("AGENTS.md", "skills/README.md"):
            with TemporaryDirectory() as root:
                index_tree(root)
                index_write(root, rel, mangle(index_read(root, rel)))
                before = {r: index_read(root, r) for r in ("AGENTS.md", "skills/README.md")}
                code, out = index_run("--root", root)
                after = {r: index_read(root, r) for r in before}
                check(f"{rel} with {label}: refused, and neither index is written",
                      code == 1 and f"[ERROR] {rel}: needs exactly one" in out
                      and after == before, out)


def test_metadata_values():
    with TemporaryDirectory() as root:
        cases = {
            "double-quoted, JSON escapes": ('"say \\"hi\\" C:\\\\x"', 'say "hi" C:\\x'),
            "single-quoted": ("'it''s'", "it's"),
            "plain with a comment": ("plain words  # note", "plain words"),
            "unicode": ('"a … b ↔ c"', "a … b ↔ c"),
        }
        for label, (raw, want) in cases.items():
            index_skill(root, "v", ['area: "knowledge"', 'title: "T"', f"router: {raw}"])
            got = gen.skill_metadata(Path(root, "skills/v/SKILL.md")).get("router")
            check(f"metadata value: {label}", got == want, got)
        for raw in ("yes", "123", "'open", '"open', "[a, b]",
                    '"Do first\\nsecond"', '"a\\r\\nb"', '"a\\u2028b"', '"Do \\ud800 work"'):
            index_skill(root, "v", ['area: "knowledge"', 'title: "T"', f"router: {raw}"])
            try:
                gen.skill_metadata(Path(root, "skills/v/SKILL.md"))
            except ValueError:
                check(f"metadata value refused: {raw}", True)
            else:
                check(f"metadata value refused: {raw}", False, raw)


def test_section_gate():
    base = ['area: "knowledge"', 'title: "T"', 'router: "R"']
    writes = base + ['writes_org: "true"', 'org_needs: "none"']
    read_back = CHECKS + "\n### Org read-back\n\n- query, wait, compare\n"
    fenced = "\n```markdown\n## Validation Checks\n\n### Org read-back\n```\n"
    cases = {
        # label: (metadata lines, body, expected problem fragment or None)
        "a skill with Validation Checks passes": (base, CHECKS, None),
        "a writing skill with an Org read-back passes": (writes, read_back, None),
        "no Validation Checks": (base, "\n## Usage\n", "add a `## Validation Checks`"),
        "headings inside a code fence do not count": (base, fenced, "add a `## Validation Checks`"),
        "writes_org without an Org read-back": (writes, CHECKS, "add an `### Org read-back`"),
        "an Org read-back without writes_org": (base, read_back, 'set writes_org: "true"'),
        "an Org read-back outside Validation Checks":
            (writes, "\n## Usage\n\n### Org read-back\n" + CHECKS, "move its `### Org read-back`"),
        "a writing skill's read-back only inside a fence":
            (writes, CHECKS + "\n~~~\n### Org read-back\n~~~\n", "add an `### Org read-back`"),
        "a heading inside an HTML comment does not count":
            (base, "\n<!--\n## Validation Checks\n-->\n", "add a `## Validation Checks`"),
        "a read-back after a later ## section is outside Validation Checks":
            (writes, CHECKS + "\n## Other\n\n### Org read-back\n", "move its `### Org read-back`"),
        "a read-back after an H1 is outside Validation Checks":
            (writes, CHECKS + "\n# Appendix\n\n### Org read-back\n", "move its `### Org read-back`"),
        "a read-back after an indented ## section is outside Validation Checks":
            (writes, CHECKS + "\n   ## Other\n\n### Org read-back\n", "move its `### Org read-back`"),
        "a read-back after a setext H2 is outside Validation Checks":
            (writes, CHECKS + "\nOther\n-----\n\n### Org read-back\n", "move its `### Org read-back`"),
        "a read-back after a setext H1 is outside Validation Checks":
            (writes, CHECKS + "\nAppendix\n========\n\n### Org read-back\n", "move its `### Org read-back`"),
        "a setext Validation Checks heading counts":
            (base, "\nValidation Checks\n-----------------\n\n- run it\n", None),
        "an indented read-back with closing hashes counts":
            (writes, CHECKS + "\n  ### Org read-back ###\n\n- query\n", None),
        "a --- after a list item is a rule, not a heading":
            (writes, CHECKS + "\n- item\n---\n\n### Org read-back\n", None),
        "a --- after a blank line is a rule, not a heading":
            (writes, CHECKS + "\n\n---\n\n### Org read-back\n", None),
        "a --- under a list item's lazy continuation is a rule":
            (writes, CHECKS + "\n- item\n  wrapped\n---\n\n### Org read-back\n", None),
        "a --- under a block quote's lazy continuation is a rule":
            (writes, CHECKS + "\n> quote\ncontinued\n---\n\n### Org read-back\n", None),
        "a --- after a block quote is a rule":
            (writes, CHECKS + "\n> quote\n---\n\n### Org read-back\n", None),
        "a --- after a table is a rule":
            (writes, CHECKS + "\n| a | b |\n|---|---|\n| 1 | 2 |\n---\n\n### Org read-back\n", None),
        "a --- under an indented paragraph in a list item, past a blank line, is a rule":
            (writes, CHECKS + "\n1. Step\n\n   More detail.\n---\n\n### Org read-back\n", None),
        "a fence on a list item's marker line hides its content and closes":
            (writes, CHECKS + "\n- ```bash\n  ## Other\n  ```\n\n### Org read-back\n", None),
        "a fence indented four spaces in a list item hides its content and closes":
            (writes, CHECKS + "\n1. Step\n\n    ```md\n    # Other\n    ```\n\n### Org read-back\n", None),
        "a --- after a *** break is a rule":
            (writes, CHECKS + "\n\n***\n---\n\n### Org read-back\n", None),
        "a --- after a ___ break is a rule":
            (writes, CHECKS + "\n\n___\n---\n\n### Org read-back\n", None),
        "a paragraph after a list, past a blank line, can be a setext heading":
            (writes, CHECKS + "\n- item\n\nOther\n---\n\n### Org read-back\n",
             "move its `### Org read-back`"),
        "a wrapped paragraph's setext heading still counts":
            (writes, CHECKS + "\nOther\nwrapped\n---\n\n### Org read-back\n",
             "move its `### Org read-back`"),
        "four-space indented ## after a paragraph is code, not a heading":
            (writes, CHECKS + "\nText.\n\n    ## Other\n\n### Org read-back\n", None),
        "a heading indented four spaces in a list item is not seen":
            (writes, CHECKS + "\n    ## Other\n\n### Org read-back\n", None),
        "a one-line ```code span``` opens no fence":
            (writes, CHECKS + "\nText.\n\n```literal```\n\n### Org read-back\n", None),
        "a four-space ``` after a paragraph is indented code, not a fence":
            (writes, CHECKS + "\nText.\n\n    ```\n\n### Org read-back\n", None),
        "a four-space ``` continuing a paragraph opens no fence":
            (writes, CHECKS + "\nText.\n    ```\n\n### Org read-back\n", None),
        "a four-space ``` inside a top-level fence does not close it":
            (writes, CHECKS + "\n```md\n    ```\n## Other\n```\n\n### Org read-back\n", None),
        "an indented closer ends a fence opened on a nested item's marker line":
            (writes, CHECKS + "\n- a\n  - ```bash\n    ```\n\n## Other\n\n### Org read-back\n",
             "move its `### Org read-back`"),
        "a tilde fence may carry backticks in its info string":
            (writes, CHECKS + "\n~~~ `x`\n## Other\n~~~\n\n### Org read-back\n", None),
        "a non-writing skill's stray read-back also asks for writes_org":
            (base, "\n## Usage\n\n### Org read-back\n" + CHECKS, 'set writes_org: "true"'),
        "an unclosed comment inside a fence hides nothing":
            (base, "\n```html\n<!-- open\n```\n" + CHECKS + "\n<!-- note -->\n", None),
        "a multi-line comment, then a real heading, counts":
            (base, "\n<!--\n## X\n-->\n" + CHECKS, None),
        "an inline <!-- in prose opens no comment":
            (base, "\nSee `<!--` for comments.\n" + CHECKS, None),
        "a heading after a closed comment counts":
            (base, "\n<!-- note -->\n" + CHECKS, None),
        "an opener indented up to three spaces still hides a heading":
            (base, "\n   <!--\n## Validation Checks\n-->\n", "add a `## Validation Checks`"),
        "an opener after a closed comment on the same line opens nothing":
            (base, "\n<!-- a --> x <!-- b\n" + CHECKS, None),
    }
    for label, (meta, body, want) in cases.items():
        with TemporaryDirectory() as root:
            index_tree(root)
            index_skill(root, "s", meta, body)
            index_run("--root", root)
            problems = gen.render_indexes(Path(root)).problems
            if want is None:
                check(f"section gate: {label}", problems == [], problems)
            else:
                check(f"section gate: {label}",
                      any(p.startswith("skills/s/SKILL.md: ") and want in p
                          for p in problems), problems)
    for raw in ('"false"', "true", '"yes"'):
        with TemporaryDirectory() as root:
            index_skill(root, "v", base + [f"writes_org: {raw}"])
            try:
                gen.skill_metadata(Path(root, "skills/v/SKILL.md"))
            except ValueError:
                check(f"writes_org value refused: {raw}", True)
            else:
                check(f"writes_org value refused: {raw}", False, raw)
    for label, lines, passes in (
            ("beside writes_org", writes + ['destructive: "true"'], True),
            ("without writes_org", base + ['destructive: "true"'], False),
            ("false", writes + ['destructive: "false"'], False),
            ("unquoted", writes + ["destructive: true"], False),
            ("empty", writes + ["destructive:"], False)):
        with TemporaryDirectory() as root:
            index_skill(root, "v", lines)
            try:
                got = gen.skill_metadata(Path(root, "skills/v/SKILL.md")).get("destructive") == "true"
            except ValueError as exc:
                got = False if "destructive" in str(exc) else exc
            check(f"destructive key {label}: {'accepted' if passes else 'refused'}", got is passes, got)


# --- Doors: what each skill needs from the person's setup -----------------------------

REPO_URL = "https://example.test/org/repo"
OUTSIDE = f"Other paths: from the plugin's or clone's root, else <{REPO_URL}/tree/main/>."
WS = "the `sf` CLI or Python, and the repository files a step names (plugin or clone)"
MCP = "a Salesforce MCP Server connector on a prepared org"


def door_error(meta):
    """The ValueError text parse_doors raises for meta, or None when it accepts it."""
    try:
        gen.parse_doors(meta)
    except ValueError as exc:
        return str(exc)
    return None


def test_door_values():
    check("the four door names, in rank order of the spec",
          gen.DOORS == ("knowledge", "mcp", "workstation", "build"), gen.DOORS)
    check("one full door is read as a tuple",
          gen.parse_doors({"min_door": "knowledge", "full_doors": "workstation"})
          == ("knowledge", ("workstation",)))
    check("two full doors keep their order; mcp_measured lets mcp in",
          gen.parse_doors({"min_door": "knowledge", "full_doors": "workstation,mcp",
                           "mcp_measured": "2026-12-20"})[1] == ("workstation", "mcp"))
    check("min_door may equal a full door",
          gen.parse_doors({"min_door": "build", "full_doors": "build"}) == ("build", ("build",)))
    check("min_door must be a door the full list opens: workstation opens for a build list",
          door_error({"min_door": "workstation", "full_doors": "build"}) is None)
    check("min_door mcp is accepted when the full list holds mcp",
          door_error({"min_door": "mcp", "full_doors": "workstation,mcp",
                      "mcp_measured": "2026-12-20"}) is None)
    bad = {
        "no keys": ({}, "min_door"),
        "no full_doors": ({"min_door": "knowledge"}, "full_doors"),
        "an unknown min_door": ({"min_door": "tier1", "full_doors": "build"}, "min_door"),
        "an unknown full door": ({"min_door": "knowledge", "full_doors": "cloud"}, "full_doors"),
        "a space after the comma": ({"min_door": "knowledge", "full_doors": "workstation, mcp",
                                     "mcp_measured": "2026-12-20"}, "full_doors"),
        "an empty entry": ({"min_door": "knowledge", "full_doors": "workstation,"}, "full_doors"),
        "a repeated door": ({"min_door": "knowledge", "full_doors": "build,build"}, "full_doors"),
        "mcp without mcp_measured": ({"min_door": "knowledge", "full_doors": "mcp"},
                                     "mcp_measured"),
        "a malformed mcp_measured": ({"min_door": "knowledge", "full_doors": "mcp",
                                      "mcp_measured": "12/20/2026"}, "mcp_measured"),
        "an impossible mcp_measured date (Feb 30)": (
            {"min_door": "knowledge", "full_doors": "mcp", "mcp_measured": "2026-02-30"},
            "mcp_measured"),
        "an out-of-range mcp_measured date": (
            {"min_door": "knowledge", "full_doors": "mcp", "mcp_measured": "2026-99-99"},
            "mcp_measured"),
        "a non-padded mcp_measured date": (
            {"min_door": "knowledge", "full_doors": "mcp", "mcp_measured": "2026-2-3"},
            "mcp_measured"),
        "mcp_measured on a skill with no mcp door": (
            {"min_door": "knowledge", "full_doors": "workstation", "mcp_measured": "2026-12-20"},
            "mcp_measured"),
        "an empty mcp_measured on a skill with no mcp door": (
            {"min_door": "knowledge", "full_doors": "build", "mcp_measured": ""}, "mcp_measured"),
        "min above full": ({"min_door": "build", "full_doors": "knowledge"}, "min_door"),
        "knowledge with another door": ({"min_door": "knowledge",
                                         "full_doors": "knowledge,workstation"}, "full_doors"),
        "build with workstation": ({"min_door": "knowledge", "full_doors": "build,workstation"},
                                   "full_doors"),
        "min workstation with an mcp-only full list": (
            {"min_door": "workstation", "full_doors": "mcp", "mcp_measured": "2026-12-20"},
            "min_door"),
        "min mcp with a workstation-only full list": (
            {"min_door": "mcp", "full_doors": "workstation"}, "min_door"),
        "min mcp with a build-only full list": ({"min_door": "mcp", "full_doors": "build"},
                                                "min_door"),
        "workstation with build": ({"min_door": "knowledge", "full_doors": "workstation,build"},
                                   "full_doors"),
    }
    for label, (meta, key) in bad.items():
        message = door_error(meta)
        check(f"refused, naming {key}: {label}", message is not None and key in message, message)
    message = door_error({"min_door": "tier1", "full_doors": "build"})
    check("the bad value is named too", message is not None and "tier1" in message, message)


def test_min_door_must_be_opened_by_full_doors():
    message = door_error({"min_door": "workstation", "full_doors": "mcp",
                          "mcp_measured": "2026-12-20"})
    check("the refusal names both values", message is not None
          and "'workstation'" in message and "'mcp'" in message, message)
    check("build in the full list opens workstation for a workstation minimum",
          door_error({"min_door": "workstation", "full_doors": "build"}) is None)
    check("build does not open mcp",
          door_error({"min_door": "mcp", "full_doors": "build"}) is not None)


def test_needs_line():
    def line(*args, **kw):
        return gen.needs_line(*args, repo_url=REPO_URL, **kw)
    BUILD = "a full clone with the build toolchain (the `toolchain` skill)"
    check("knowledge only needs just the skill files",
          line("knowledge", ("knowledge",)) == "**Needs:** these skill files only.")
    check("read and plan from the files, run with the workstation",
          line("knowledge", ("workstation",)) == (
              f"**Needs:** To read and plan: these skill files. To run every step: {WS}. "
              + OUTSIDE))
    check("an mcp door names the connector, several full doors join with or, in listed order",
          line("knowledge", ("workstation", "mcp")) == (
              f"**Needs:** To read and plan: these skill files. To run every step: {WS} or "
              f"{MCP}. " + OUTSIDE))
    check("the listed order is kept, not sorted",
          line("knowledge", ("mcp", "workstation")) == (
              f"**Needs:** To read and plan: these skill files. To run every step: {MCP} or "
              f"{WS}. " + OUTSIDE))
    check("the build door names the toolchain skill",
          line("knowledge", ("build",)) == (
              f"**Needs:** To read and plan: these skill files. To run every step: {BUILD}. "
              + OUTSIDE))
    check("the toolchain skill's own line does not point at itself",
          line("build", ("build",), skill_id="toolchain") == (
              "**Needs:** To read, plan and run every step: a full clone; this skill sets up "
              "the build toolchain. " + OUTSIDE))
    check("the setup skill's own line says it sets up what is missing",
          line("knowledge", ("workstation",), skill_id="setup") == (
              "**Needs:** To read and plan: these skill files. To run every step: the `sf` CLI, "
              "Python and the repository files (plugin or clone); this skill sets up what is "
              "missing. " + OUTSIDE))
    check("another skill's id keeps the pointer",
          "`toolchain` skill" in line("knowledge", ("build",), skill_id="other"))
    check("a minimum that is the only full door is said once",
          line("workstation", ("workstation",)) == (
              f"**Needs:** To read, plan and run every step: {WS}. " + OUTSIDE))
    check("a minimum below the full door is named first",
          line("workstation", ("build",)) == (
              f"**Needs:** To read and plan: {WS}. To run every step: {BUILD}. " + OUTSIDE))
    check("the URL sits in angle brackets so the closing period is not part of it",
          "/tree/main/>." in line("knowledge", ("build",)))
    check("the link comes from the repo_url given, with one trailing slash tolerated",
          gen.needs_line("knowledge", ("build",), repo_url="https://h.test/a/b/").endswith(
              "<https://h.test/a/b/tree/main/>."))
    check("a skill whose commands name the root says how",
          line("workstation", ("workstation",), root_in_commands=True).endswith(
              f"{WS}. Other paths: from the plugin's or clone's root (`<skill_dir>/../..` in commands), "
              f"else <{REPO_URL}/tree/main/>."))
    check("door_label: the same door once, else minimum arrow full",
          gen.door_label("knowledge", ("knowledge",)) == "knowledge"
          and gen.door_label("build", ("build",)) == "build"
          and gen.door_label("knowledge", ("build",)) == "knowledge \u2192 build"
          and gen.door_label("knowledge", ("workstation", "mcp")) == "knowledge \u2192 workstation, mcp")


DOORS_META = ['min_door: "knowledge"', 'full_doors: "workstation"']
NEEDS_WS = (f"**Needs:** To read and plan: these skill files. To run every step: {WS}. "
            + OUTSIDE)


def needs_tree(root, body="# X\n", meta=None, skills=None):
    """A throwaway index tree whose skill `s` has the given body after its front matter."""
    index_tree(root, skills={} if skills is None else skills)
    index_skill(root, "s", ['area: "knowledge"', 'title: "S"', 'router: "R"',
                            *(DOORS_META if meta is None else meta)], CHECKS)
    path = Path(root, "skills/s/SKILL.md")
    head = path.read_text(encoding="utf-8").split("# X\n")[0]
    index_write(root, "skills/s/SKILL.md", head + body + CHECKS)


def skill_text(root):
    return index_read(root, "skills/s/SKILL.md")


def test_needs_region_written():
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\n\nIntro.\n")
        before = skill_text(root)
        code, out = index_run("--root", root)
        text = skill_text(root)
        region = f"{gen.NEEDS_BEGIN}\n{NEEDS_WS}\n{gen.NEEDS_END}\n"
        check("a run exits 0 and inserts the region right after the first heading",
              code == 0 and f"# S\n\n{region}\nIntro.\n" in text, (code, out, text))
        check("the bytes outside the inserted lines are identical",
              text.replace(f"{region}\n", "", 1) == before, text)
        code, out = index_run("--root", root)
        check("a second run changes nothing", code == 0 and skill_text(root) == text and "current" in out, out)
        code, out = index_run("--check", "--root", root)
        check("--check passes on the generated tree", code == 0, out)
        index_write(root, "skills/s/SKILL.md", text.replace(NEEDS_WS, "**Needs:** anything."))
        hand = skill_text(root)
        code, out = index_run("--check", "--root", root)
        check("--check fails when the line is hand-edited, with a diff, and writes nothing",
              code == 1 and "+" + NEEDS_WS in out and skill_text(root) == hand, out)
        index_run("--root", root)
        check("a run restores a hand-edited line", skill_text(root) == text, skill_text(root))
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\nNo blank line.\n")
        index_run("--root", root)
        check("a heading with no blank line after it gets one after the region",
              f"{gen.NEEDS_END}\n\nNo blank line.\n" in skill_text(root), skill_text(root))
    with TemporaryDirectory() as root:
        needs_tree(root, "```\n# not a heading\n```\n\n# S\n")
        index_run("--root", root)
        check("a heading inside a code fence is not the first heading",
              skill_text(root).index(gen.NEEDS_BEGIN) > skill_text(root).index("# S\n"),
              skill_text(root))
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\r\n\r\nIntro.\r\n")
        index_run("--root", root)
        text = skill_text(root)
        check("a CRLF file gets CRLF lines",
              f"# S\r\n\r\n{gen.NEEDS_BEGIN}\r\n{NEEDS_WS}\r\n{gen.NEEDS_END}\r\n\r\nIntro." in text, repr(text))
    refusals = {
        "a bad door value": dict(meta=['min_door: "tier1"', 'full_doors: "build"'],
                                 value="tier1"),
        "knowledge with another door": dict(
            meta=['min_door: "knowledge"', 'full_doors: "knowledge,workstation"'],
            value="knowledge,workstation"),
        "a missing door value": dict(meta=['min_door: "knowledge"', 'full_doors: ""']),
        "a begin marker with no end": dict(body=f"# S\n\n{gen.NEEDS_BEGIN}\n"),
        "an end marker with no begin": dict(body=f"# S\n\n{gen.NEEDS_END}\n"),
        "a repeated region": dict(body=(f"# S\n\n{gen.NEEDS_BEGIN}\nx\n{gen.NEEDS_END}\n"
                                        f"{gen.NEEDS_BEGIN}\nx\n{gen.NEEDS_END}\n")),
        "markers out of order": dict(body=f"# S\n\n{gen.NEEDS_END}\n{gen.NEEDS_BEGIN}\n"),
        "no heading": dict(body="Just text.\n"),
        "no heading, but a region already there": dict(
            body=f"Just text.\n\n{gen.NEEDS_BEGIN}\nSTALE-OLD\n{gen.NEEDS_END}\n"),
    }
    for label, kwargs in refusals.items():
        with TemporaryDirectory() as root:
            needs_tree(root, **{k: v for k, v in kwargs.items() if k != "value"})
            files = {rel: index_read(root, rel) for rel in
                     ("skills/s/SKILL.md", "AGENTS.md", "skills/README.md",
                      ".claude/skill-manifest.yml")}
            code, out = index_run("--root", root)
            after = {rel: index_read(root, rel) for rel in files}
            check(f"refused with nothing written, naming the skill: {label}",
                  code == 1 and after == files and "skill" in out and "/s/SKILL.md" in out
                  and ("value" not in kwargs or kwargs["value"] in out), out)


def test_root_in_commands():
    how = "(`<skill_dir>/../..` in commands)"
    script = '`python "<skill_dir>/../../scripts/x.py"`'
    for label, body, page, expected in (
            ("a script command in SKILL.md", script, "", True),
            ("a script command in a reference file", "", script, True),
            ("a module command", 'PYTHONPATH="<skill_dir>/../.." python -m scripts.x', "", True),
            ("the skill's own script", '`python3 "<skill_dir>/scripts/x.py"`', "", False),
            ("a path without the placeholder", "`python scripts/x.py`", "[x](../../scripts/x.py)", False)):
        with TemporaryDirectory() as root:
            needs_tree(root, f"# S\n\n{body}\n")
            index_write(root, "skills/s/references/r.md", f"# R\n\n{page}\n")
            index_run("--root", root)
            check(f"the Needs line names the root in commands: {label}: {expected}",
                  (how in skill_text(root)) == expected, skill_text(root))
            text = skill_text(root)
            index_write(root, "skills/s/SKILL.md", text.replace(body, "") if body else text)
            index_write(root, "skills/s/references/r.md", "# R\n")
            index_run("--root", root)
            check(f"the words go when the command goes: {label}", how not in skill_text(root), skill_text(root))


def test_a_page_that_is_not_utf8_is_named():
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\n")
        index_write(root, "skills/s/references/r.md", "# R\n")
        index_run("--root", root)
        (Path(root) / "skills/s/references/r.md").write_bytes(b"# R\n\xff\n")
        code, out = index_run("--root", root)
        check("a reference file that is not UTF-8 is named in the error",
              code != 0 and "skills/s/references/r.md" in out and "Traceback" not in out, out)


@contextmanager
def read_fault(path, fails):
    """The n-th read of `path` raises the error that `fails(n)` numbers, if any. Yields those numbers so far."""
    reads, real_open, real_read_text = [], open, Path.read_text

    def count(name):
        if Path(name) == path:
            reads.append(fails(len(reads) + 1))
            if reads[-1]:
                raise OSError(reads[-1], os.strerror(reads[-1]), str(name))

    def opened(name, *args, **kwargs):
        count(name)
        return real_open(name, *args, **kwargs)

    def read_text(self, *args, **kwargs):
        count(self)
        return real_read_text(self, *args, **kwargs)

    gen.open, Path.read_text = opened, read_text
    try:
        yield reads
    finally:
        del gen.open
        Path.read_text = real_read_text


def every_file(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in Path(root).rglob("*") if p.is_file()}


def changed_files(before, after):
    """The paths that were added, removed or given other bytes."""
    return sorted(rel for rel in {*before, *after} if before.get(rel) != after.get(rel))


def org_needs_page_tree(root):
    block_tree(root)
    index_run("--root", root)
    index_write(root, "AGENTS.md", f"{gen.BEGIN}\n{gen.END}\n")  # so that there is something to write


def skill_tree(root):
    tree(root, [ALPHA, BETA])


#: A declared skill, a new one, a page that only the scans for links and commands read, and an
#: org needs file, each in a tree that is out of date.
SKILL_FILES = {"skills/beta/SKILL.md": skill_tree, "skills/delta/SKILL.md": skill_tree,
               "skills/delta/ref/one.md": skill_tree,
               "skills/s/references/org-needs.md": org_needs_page_tree}
NO_PERMISSION = "Permission denied"


def test_a_failed_read_of_a_skill_file_stops_the_run():
    """Whichever read it is: one line, exit 1 and the same files, paths and bytes."""
    for rel, build in SKILL_FILES.items():
        for argv in ((), ("--check",)):
            wrong, nth = [], 0
            while True:
                nth += 1
                with TemporaryDirectory() as root:
                    build(root)
                    before = every_file(root)
                    with read_fault(Path(root, rel), lambda n: n == nth and errno.EACCES) as reads:
                        try:
                            code, out = index_run(*argv, "--root", root)
                        except OSError as exc:
                            code, out = "traceback", str(exc)
                    if not any(reads):
                        break
                    changed = changed_files(before, every_file(root))
                    if (code, out, changed) != (1, f"[ERROR] {rel} cannot be read ({NO_PERMISSION})\n", []):
                        wrong.append((nth, code, out, changed))
            check(f"whichever read of {rel} fails, {argv or 'write mode'} gives one line and changes no file",
                  nth > 1 and not wrong, f"{nth - 1} reads; wrong: {wrong}")


def test_a_skill_file_that_is_never_readable_is_one_line():
    def folder(page):
        page.unlink()
        page.mkdir()

    def not_utf8(page):
        page.write_bytes(page.read_bytes() + b"\xff\n")

    for rel, build in SKILL_FILES.items():
        for reason, spoil in (("Is a directory", folder), ("'utf-8' codec", not_utf8)):
            if spoil is folder and rel.endswith("one.md"):
                continue  # a folder is no page, so nothing reads it
            for argv in ((), ("--check",)):
                with TemporaryDirectory() as root:
                    build(root)
                    spoil(Path(root, rel))
                    before = every_file(root)
                    try:
                        code, out = index_run(*argv, "--root", root)
                    except OSError as exc:
                        code, out = "traceback", str(exc)
                    check(f"one line with the path and the reason, and no file changed: {rel}, {reason}, {argv}",
                          code == 1 and out.startswith(f"[ERROR] {rel} cannot be read ({reason}")
                          and out.count("\n") == 1 and changed_files(before, every_file(root)) == [], (code, out))


@contextmanager
def unsearchable(folder, number=errno.EACCES):
    """As if `folder` had no search permission: nothing below it can be looked up. Patched, so root sees it too."""
    real_stat = Path.stat

    def denied(self, *args, **kwargs):
        if folder in self.parents:
            raise OSError(number, os.strerror(number), str(self))
        return real_stat(self, *args, **kwargs)

    Path.stat = denied
    try:
        yield
    finally:
        Path.stat = real_stat


def test_a_folder_that_cannot_be_searched_is_one_line():
    """Discovery, not the read, is what fails here: same line, exit 1 and no file changed."""
    listed = ALPHA.replace("skills/alpha/gone.md", "skills/alpha/private/data.json")
    for folder, named, entries in (("skills/beta", "skills/beta/SKILL.md", [ALPHA, BETA]),
                                   ("skills/delta/ref", "skills/delta/ref/one.md", [ALPHA, BETA]),
                                   ("skills/alpha/private", "skills/alpha/private/data.json", [listed, BETA])):
        for git in (False, True):
            if git and folder == "skills/alpha/private":
                continue  # git lists the file, so this is the case above
            for argv in ((), ("--check",)):
                with TemporaryDirectory() as tmp:
                    root = Path(tmp).resolve()
                    tree(root, entries)
                    if git:
                        subprocess.run(["git", "init", "-q", str(root)], check=True, env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
                    before = every_file(root)
                    with unsearchable(root / folder):
                        try:
                            code, out = index_run(*argv, "--root", str(root))
                        except OSError as exc:
                            code, out = "traceback", str(exc)
                    check(f"one line naming the path, and no file changed: {folder}, git={git}, {argv}",
                          (code, out) == (1, f"[ERROR] {named} cannot be read ({NO_PERMISSION})\n")
                          and changed_files(before, every_file(root)) == [], (code, out))


def test_a_control_character_in_a_path_does_not_split_the_line():
    for name, shown in (("we\nird", r"we\nird"), ("we\rird", r"we\rird"), ("we\x1bird", r"we\x1bird"),
                        ("we\u2028ird", r"we\u2028ird")):
        for rel in (f"skills/{name}/SKILL.md", f"skills/beta/{name}.md"):
            with TemporaryDirectory() as root:
                skill_tree(root)
                write(root, rel)
                Path(root, rel).write_bytes(b"\xff\n")
                before = every_file(root)
                code, out = index_run("--root", root)
                want = f"[ERROR] {rel.replace(name, shown)} cannot be read ('utf-8' codec"
                check(f"one line with the character escaped, and no file changed: {rel!r}",
                      code == 1 and out.startswith(want) and len(out.splitlines()) == 1
                      and changed_files(before, every_file(root)) == [], (code, out))
                try:
                    gen.render_indexes(Path(root))
                    said = "no error"
                except gen.UnreadableSkillFile as exc:
                    said = str(exc)
                check(f"and so is the error other scripts print: {rel!r}",
                      shown in said and len(said.splitlines()) == 1, said)


def test_nothing_reads_the_file_again_after_it_failed():
    for rel, build in SKILL_FILES.items():
        for argv in ((), ("--check",)):
            with TemporaryDirectory() as root:
                build(root)
                with read_fault(Path(root, rel), lambda n: errno.EACCES) as reads:
                    code = index_run(*argv, "--root", root)[0]
                check(f"the first failed read ends the run, with no second pass: {rel}, {argv}",
                      code == 1 and len(reads) == 1, (code, len(reads)))


def test_git_is_asked_again_by_every_run():
    """A listing kept from an earlier call in the same process would leave a new page out."""
    with TemporaryDirectory() as root:
        skill_tree(root)
        subprocess.run(["git", "init", "-q", root], check=True,
                       env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
        with read_fault(Path(root, "skills/beta/SKILL.md"), lambda n: errno.EACCES):
            failed = index_run("--root", root)[0]
        for name, after in (("first.md", "a failed run"), ("second.md", "a successful run")):
            write(root, f"skills/beta/{name}")
            code, out = index_run("--root", root)
            listed = entry_of(Path(root, ".claude/skill-manifest.yml").read_text(), "beta")
            check(f"a page added after {after} is listed by the next run",
                  failed == 1 and code == 0 and f"        - skills/beta/{name}" in listed, (failed, code, out, listed))


def test_a_manifest_problem_writes_no_output():
    """One entry the generator cannot regenerate holds back every other file too."""
    inline = BETA.replace("      auto_generated_subfiles:", "      sub_skills: [a.md]\n      auto_generated_subfiles:")
    for label, entries, said in (("a format error in one entry", [ALPHA, inline], "beta: left as written"),
                                 ("an entry whose folder is gone", [ALPHA, BETA, STALE], "stale: declared"),
                                 ("a comment between entries", [ALPHA, "    # x\n" + BETA], "outside the shape")):
        with TemporaryDirectory() as root:
            skill_tree(root)
            write(root, ".claude/skill-manifest.yml", HEADER + "\n".join(entries) + FOOTER)
            write(root, "AGENTS.md", f"{gen.BEGIN}\n{gen.END}\n")
            before = every_file(root)
            code, out = index_run("--root", root)
            check(f"{label}: exit 1, the problem named, and every file as it was",
                  code == 1 and said in out and "Nothing written" in out
                  and changed_files(before, every_file(root)) == [], (code, out, changed_files(before, every_file(root))))


def test_a_broken_link_for_a_skill_md_is_still_found_without_git():
    """Outside a work tree the folder entry decides, so a link that leads nowhere is read and reported."""
    for label, target in (("dangling", "nowhere"), ("self-pointing", "SKILL.md"),
                          ("under a file", "../alpha/SKILL.md/x")):
        for argv in ((), ("--check",)):
            with TemporaryDirectory() as root:
                skill_tree(root)
                Path(root, "skills/new").mkdir()
                Path(root, "skills/new/SKILL.md").symlink_to(target)
                before = every_file(root)
                code, out = index_run(*argv, "--root", root)
                check(f"one line naming the file, and no file changed: {label}, {argv}",
                      code == 1 and out.startswith("[ERROR] skills/new/SKILL.md cannot be read (")
                      and len(out.splitlines()) == 1 and changed_files(before, every_file(root)) == [], (code, out))


def test_a_backslash_in_a_name_is_not_read_as_an_escape():
    said = []
    for name in ("we\nird", "we\\nird"):
        with TemporaryDirectory() as root:
            skill_tree(root)
            write(root, f"skills/beta/{name}.md")
            Path(root, f"skills/beta/{name}.md").write_bytes(b"\xff\n")
            said.append(index_run("--root", root)[1].split(" cannot be read")[0])
    check("a line feed and the two characters backslash-n give different lines",
          said == [r"[ERROR] skills/beta/we\nird.md", r"[ERROR] skills/beta/we\\nird.md"], said)


def test_any_other_failure_to_look_a_file_up_is_reported_too():
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        skill_tree(root)
        before = every_file(root)
        with unsearchable(root / "skills/beta", errno.EIO):
            code, out = index_run("--root", str(root))
        check("an I/O error on the lookup is one line, and no file changed",
              (code, out) == (1, f"[ERROR] skills/beta/SKILL.md cannot be read ({os.strerror(errno.EIO)})\n")
              and changed_files(before, every_file(root)) == [], (code, out))


def test_check_shows_the_diffs_beside_a_manifest_problem():
    with TemporaryDirectory() as root:
        skill_tree(root)
        write(root, ".claude/skill-manifest.yml", HEADER + "\n".join([ALPHA, BETA, STALE]) + FOOTER)
        code, out = index_run("--check", "--root", root)
        check("--check with a problem and drift prints both",
              code == 1 and "[ERROR] stale: declared" in out and "+++ .claude/skill-manifest.yml (generated)" in out,
              (code, out))


def test_a_manifest_problem_with_nothing_to_write_still_fails():
    with TemporaryDirectory() as root:
        skill_tree(root)
        index_run("--root", root)
        manifest = Path(root, ".claude/skill-manifest.yml")
        manifest.write_text(manifest.read_text().replace(FOOTER, "\n" + STALE + FOOTER))
        for argv in ((), ("--check",)):
            code, out = index_run(*argv, "--root", root)
            check(f"a problem and no drift exits 1: {argv}",
                  code == 1 and out.startswith("[ERROR] stale: declared") and len(out.splitlines()) == 1, (code, out))


def test_a_run_after_a_failed_read_is_like_a_first_run():
    for rel, build in SKILL_FILES.items():
        with TemporaryDirectory() as clean, TemporaryDirectory() as root:
            build(clean)
            build(root)
            want = index_run("--root", clean)
            with read_fault(Path(root, rel), lambda n: errno.EACCES):
                try:
                    failed = index_run("--root", root)[0]
                except OSError:
                    failed = "traceback"
            again = index_run("--root", root)
            check(f"the next run in the same process succeeds and writes what a first run does: {rel}",
                  failed == 1 and want[0] == 0 and again == want and every_file(root) == every_file(clean),
                  (failed, again, want))


def test_the_manifest_check_reports_a_failed_read_as_its_own_error():
    with TemporaryDirectory() as root:
        skill_tree(root)
        index_run("--root", root)
        manifest = {"_manifest_path": str(Path(root, ".claude/skill-manifest.yml")),
                    "foundations": {"_resolved": type("Resolved", (), {"path": Path(root)})}}

        def audit():
            buf = io.StringIO()
            with redirect_stdout(buf):
                try:
                    ok = skill_manifest._audit_generated(manifest)
                except OSError as exc:
                    ok = str(exc)
            return ok, buf.getvalue()

        page, wrong, nth = Path(root, "skills/beta/SKILL.md"), [], 0
        while True:
            nth += 1
            with read_fault(page, lambda n: n == nth and errno.EACCES) as reads:
                got = audit()
            if not any(reads):
                break
            if got != (False, f"  [ERROR] skill list cannot be generated: {page} cannot be read ({NO_PERMISSION})\n"):
                wrong.append((nth, got))
        check("skill_manifest.py --check: whichever read fails, one line in its own form",
              nth > 1 and not wrong, wrong)
        check("and it passes when the file can be read again", audit()[0] is True, audit())


def test_a_region_away_from_the_heading_is_rewritten_in_place():
    body = f"# S\n\nIntro.\n\n{gen.NEEDS_BEGIN}\nSTALE-OLD\n{gen.NEEDS_END}\n\nMore.\n"
    with TemporaryDirectory() as root:
        needs_tree(root, body)
        code, out = index_run("--root", root)
        text = skill_text(root)
        check("a region below other text keeps its place and is rewritten",
              code == 0 and text.index("Intro.") < text.index(NEEDS_WS) and "STALE-OLD" not in text
              and text.count(gen.NEEDS_BEGIN) == 1, out + text)


def test_first_heading_edge_cases():
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\n")
        front = skill_text(root).split("# S\n")[0].replace("---\n", "---\n# yaml comment\n", 1)
        index_run("--root", root)  # the entry: a new one cannot be made from a file with a BOM
        index_write(root, "skills/s/SKILL.md", "\ufeff" + front + "# S\n" + CHECKS)
        index_run("--root", root)
        text = skill_text(root)
        check("a BOM does not hide the front matter: its `# ` comment is not the heading",
              text.index(gen.NEEDS_BEGIN) > text.index("\n# S\n") and text.startswith("\ufeff---"),
              text)
    with TemporaryDirectory() as root:
        needs_tree(root, "<!--\n# not a title\n-->\n\n# S\n")
        index_run("--root", root)
        text = skill_text(root)
        check("a `# ` line inside a multi-line HTML comment is not the heading",
              text.index(gen.NEEDS_BEGIN) > text.index("\n# S\n"), text)
    with TemporaryDirectory() as root:
        needs_tree(root, "<!-- # one line --> text\n\n# S\n")
        index_run("--root", root)
        text = skill_text(root)
        check("a one-line comment holding `# ` is not the heading either",
              text.index(gen.NEEDS_BEGIN) > text.index("\n# S\n"), text)


def test_repo_url_from_manifest():
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\n")
        index_write(root, ".claude/skill-manifest.yml", INDEX_MANIFEST.replace(
            REPO_URL, "https://example.test/other/place"))
        index_run("--root", root)
        check("the Needs line links the manifest's repo_url",
              "<https://example.test/other/place/tree/main/>." in skill_text(root), skill_text(root))
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\n")
        index_write(root, ".claude/skill-manifest.yml", "foundations:\n  name: x\n  skills:\n")
        before = skill_text(root)
        code, out = index_run("--root", root)
        check("a manifest with no repo_url is refused with nothing written",
              code == 1 and "repo_url" in out and skill_text(root) == before, out)


def test_repo_url_is_the_foundations_one():
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\n")
        index_write(root, ".claude/skill-manifest.yml", INDEX_MANIFEST.replace(
            "foundations:\n", "other:\n  repo_url: https://example.test/first/one\n\nfoundations:\n")
            + "\nlater:\n  repo_url: https://example.test/last/one\n")
        index_run("--root", root)
        check("two repo_url keys: the foundations section's is the link",
              "<https://example.test/org/repo/tree/main/>" in skill_text(root)
              and "first/one" not in skill_text(root) and "last/one" not in skill_text(root),
              skill_text(root))
    check("a repo_url only in another section is not foundations'",
          gen._foundations_repo_url("foundations:\n  name: x\npmos:\n  repo_url: u\n") == "")


@contextmanager
def parser_backend(module):
    """Both manifest parsers: PyYAML (`module`), or the stdlib fallback (None)."""
    kept = skill_manifest.yaml
    skill_manifest.yaml = module
    try:
        yield
    finally:
        skill_manifest.yaml = kept


def test_repo_url_uses_manifest_parser():
    url = "https://example.test/a/b"
    cases = (
        ("a quoted key", f'foundations:\n  "repo_url": "{url}"\n', url),
        ("a quoted value", f"foundations:\n  repo_url: '{url}'\n", url),
        ("an inline comment", f"foundations:\n  repo_url: {url}  # the link\n", url),
        ("a trailing slash is kept", f"foundations:\n  repo_url: {url}/\n", url + "/"),
        ("surrounding space inside quotes", f'foundations:\n  repo_url: " {url} "\n', url),
        ("a comment in place of the value", "foundations:\n  repo_url: # absent\n", ""),
        ("only another section has one", f"foundations:\n  name: x\npmos:\n  repo_url: {url}\n", ""),
        ("only a nested key", f"foundations:\n  nested:\n    repo_url: {url}\n", ""),
        ("only an environment variable", "foundations:\n  repo_url_env: RLM_TEST_URL\n", ""),
    )
    for label, text, want in cases:
        got = []
        # The installed parser (PyYAML, where it is) and the stdlib fallback.
        for module in (skill_manifest.yaml, None):
            with parser_backend(module):
                got.append(gen._foundations_repo_url(text))
        check(f"repo_url, both parsers: {label}", got == [want, want], repr(got))


def test_repo_url_failure_writes_nothing():
    good = f"  repo_url: {REPO_URL}\n"
    assert INDEX_MANIFEST.count(good) == 1
    lines = (("blank", '  repo_url: ""\n'), ("comment only", "  repo_url: # absent\n"),
             ("null", "  repo_url: null\n"), ("an integer", "  repo_url: 5\n"), ("a list", "  repo_url: [a]\n"))
    cases = [(label, INDEX_MANIFEST.replace(good, line), "has no `repo_url`", "kept") for label, line in lines]
    block = INDEX_MANIFEST + "\nlater:\n  note: |\n    x\n"
    cases.append(("a block scalar, stdlib fallback", block, "cannot parse", None))
    # PyYAML takes a block scalar; what it refuses is a syntax error.
    refused = INDEX_MANIFEST + "\nlater:\n  note: [\n" if skill_manifest.yaml is not None else block
    cases.append(("text the installed parser refuses", refused, "cannot parse", "kept"))
    for label, manifest, said, backend in cases:
        with TemporaryDirectory() as root, parser_backend(None if backend is None else skill_manifest.yaml):
            needs_tree(root, "# S\n")
            index_write(root, ".claude/skill-manifest.yml", manifest)
            before = every_file(root)
            for mode in ([], ["--check"]):
                code, out = index_run(*mode, "--root", root)
                problems = [line for line in out.splitlines() if "repo_url" in line or "cannot parse" in line]
                check(f"repo_url {label} {mode}: exit 1, one manifest problem, every file as it was",
                      code == 1 and len(problems) == 1 and said in problems[0]
                      and changed_files(before, every_file(root)) == [], (code, out))
    result = None
    with TemporaryDirectory() as root:
        needs_tree(root, "# S\n")
        index_write(root, ".claude/skill-manifest.yml", "foundations:\n- x\n")
        result = gen.render_indexes(Path(root))
    check("a foundations section that is not a mapping declares no repo_url",
          any("has no `repo_url`" in p for p in result.problems)
          and all(old == new for old, new in result.files.values()), result.problems)


def test_repo_url_that_would_break_the_link_writes_nothing():
    """A value with white space or a control character in it, or a block scalar marker the
    fallback read as text, would write a broken Needs line that the next check accepts."""
    url = "https://example.test/org/repo"
    good = f"  repo_url: {REPO_URL}\n"
    both = (("installed", skill_manifest.yaml), ("fallback", None))
    decoded = (("installed", skill_manifest.yaml),) if skill_manifest.yaml is not None else ()
    cases = [("a space inside", f'  repo_url: "{url}/a b"\n', both),
             ("a tab inside", f'  repo_url: "{url}/a\tb"\n', both),
             ("a no-break space inside", f'  repo_url: "{url}/a\u00a0b"\n', both),
             ("a zero-width space inside", f'  repo_url: "{url}/a\u200bb"\n', both),
             ("an indented |2- block", f"  repo_url: |2-\n    {url}\n", (("fallback", None),)),
             ("an indented >2- block", f"  repo_url: >2-\n    {url}\n", (("fallback", None),)),
             # Only PyYAML decodes an escape or joins the lines of a block.
             ("an escaped line break", f'  repo_url: "{url}\\ncontinued"\n', decoded),
             ("an end marker between line breaks", f'  repo_url: "{url}\\n{gen.NEEDS_END}\\nx"\n', decoded),
             ("a literal block of two lines", f"  repo_url: |\n    {url}\n    continued\n", decoded)]
    for label, line, parsers in cases:
        for mode in ([], ["--check"]):
            wrong = []
            for name, module in parsers:
                with TemporaryDirectory() as root, parser_backend(module):
                    needs_tree(root, "# S\n")
                    index_write(root, ".claude/skill-manifest.yml", INDEX_MANIFEST.replace(good, line))
                    before = every_file(root)
                    code, out = index_run(*mode, "--root", root)
                    errors = [text for text in out.splitlines() if text.startswith("[ERROR]")]
                    if not (code == 1 and len(errors) == 1 and "`repo_url` cannot be a link" in errors[0]
                            and changed_files(before, every_file(root)) == []):
                        wrong.append((name, code, out))
            check(f"repo_url with {label} {mode}: exit 1, one error line, every file as it was", not wrong, wrong)


def test_needs_markers_inside_a_fence_are_not_the_region():
    example = f"```\n{gen.NEEDS_BEGIN}\nSTALE-EXAMPLE\n{gen.NEEDS_END}\n```\n"
    with TemporaryDirectory() as root:
        needs_tree(root, f"# S\n\nExample:\n\n{example}")
        index_run("--root", root)
        text = skill_text(root)
        check("a fenced example keeps its markers and the real region is added after the heading",
              example in text and text.count(gen.NEEDS_BEGIN) == 2
              and text.index(NEEDS_WS) < text.index(example), text)
        code, out = index_run("--check", "--root", root)
        check("and a second run is stable", code == 0, out)
    with TemporaryDirectory() as root:
        needs_tree(root, f"# S\n\n{gen.NEEDS_BEGIN}\nSTALE-EXAMPLE\n{gen.NEEDS_END}\n\n{example}")
        index_run("--root", root)
        text = skill_text(root)
        check("a real region is rewritten while the fenced one is left alone",
              example in text and NEEDS_WS in text and text.count("STALE-EXAMPLE") == 1,
              text)


def three_runs(root):
    """The skill text after each of three generator runs, and every run's exit code."""
    codes, texts = [], []
    for _ in range(3):
        code, out = index_run("--root", root)
        codes.append((code, out))
        texts.append(skill_text(root))
    return codes, texts


def stable(codes, texts):
    return all(code == 0 for code, _ in codes) and texts[0] == texts[1] == texts[2]


def test_one_line_code_spans_and_comments_are_not_fences():
    # Every scanner reads a skill's lines through the one walker, so a one-line ``` span
    # or a fence marker inside an HTML comment cannot open a fence for one and not another.
    stale = f"{gen.NEEDS_BEGIN}\nSTALE-OLD\n{gen.NEEDS_END}\n"
    with TemporaryDirectory() as root:
        needs_tree(root, "```x``` is inline code.\n\n# S\n\nIntro.\n")
        codes, texts = three_runs(root)
        text = texts[-1]
        check("a one-line ``` code span before the title does not hide the title",
              codes[0][0] == 0 and text.count(gen.NEEDS_BEGIN) == 1
              and text.index("\n# S\n") < text.index(NEEDS_WS) < text.index("Intro."),
              codes[0][1] + text)
        check("and three runs are byte-identical", stable(codes, texts), codes)
    for label, body in (
            ("an HTML comment holding a fence marker before the title",
             f"<!--\n```\n-->\n\n# S\n\n{stale}\nMore.\n"),
            ("an HTML comment holding a fence marker between the title and the region",
             f"# S\n\n<!-- note\n```\n-->\n\n{stale}\nMore.\n"),
            ("a one-line ``` code span before the region",
             f"# S\n\n```cci task run x``` runs it.\n\n{stale}\nMore.\n")):
        with TemporaryDirectory() as root:
            needs_tree(root, body)
            codes, texts = three_runs(root)
            text = texts[-1]
            check(f"{label}: the existing region is rewritten, not duplicated",
                  codes[0][0] == 0 and text.count(gen.NEEDS_BEGIN) == 1
                  and "STALE-OLD" not in text and NEEDS_WS in text, codes[0][1] + text)
            check(f"{label}: three runs are byte-identical", stable(codes, texts), codes)


def test_router_needs_column():
    with TemporaryDirectory() as root:
        index_tree(root, skills={})
        index_skill(root, "one", ['area: "knowledge"', 'title: "One"', 'router: "Do one"',
                                  'min_door: "knowledge"', 'full_doors: "workstation,mcp"',
                                  'mcp_measured: "2026-12-20"'])
        index_skill(root, "two", ['area: "knowledge"', 'title: "Two"', 'router: "Do two"'])
        router = gen.render_indexes(Path(root)).files[gen.ROUTER][1]
        check("the router header has a Needs column before the entry point",
              "| I need to... | Skill | Needs | Entry Point |\n|---|---|---|---|" in router.replace(
                  "|-------------|-------|-------|-------------|", "|---|---|---|---|"), router)
        check("the Needs cell shows minimum, arrow, full; one door when equal",
              "| Do one | One | knowledge \u2192 workstation, mcp | [one/SKILL.md](one/SKILL.md) |" in router
              and "| Do two | Two | knowledge | [two/SKILL.md](two/SKILL.md) |" in router, router)


def test_manifest_entry_doors():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        alpha = entry_of(gen.render(text, Path(root)).text, "alpha")
        check("min_door and full_doors follow path and version in the manifest entry",
              alpha[1:5] == ["      path: skills/alpha/SKILL.md", '      version: "1.2.3"',
                             '      min_door: "knowledge"', '      full_doors: "knowledge"'], alpha)
        again = gen.render(gen.render(text, Path(root)).text, Path(root))
        check("a second render changes nothing", again.text == gen.render(text, Path(root)).text)
        write(root, "skills/beta/SKILL.md", "---\nname: beta\ndescription: Beta.\n"
              'metadata:\n  area: "builds"\n  title: "Beta"\n  router: "Do beta"\n'
              '  min_door: "oops"\n  full_doors: "build"\n---\n' + CHECKS)
        result = gen.render(text, Path(root))
        check("a bad door value leaves that entry alone and is reported by id",
              any(p.startswith("beta") and "min_door" in p for p in result.problems)
              and entry_of(result.text, "beta") == entry_of(text, "beta"), result.problems)


def test_mcp_measured_is_copied_into_the_manifest_entry_when_set():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        write(root, "skills/beta/SKILL.md", "---\nname: beta\ndescription: Beta.\n"
              'metadata:\n  area: "builds"\n  title: "Beta"\n  router: "Do beta"\n'
              '  min_door: "mcp"\n  full_doors: "mcp"\n  mcp_measured: "2026-12-20"\n---\n\n# Beta\n'
              + CHECKS)
        rendered = gen.render(text, Path(root))
        beta = entry_of(rendered.text, "beta")
        check("mcp_measured follows full_doors in the entry", rendered.problems == []
              and beta[2:5] == ['      min_door: "mcp"', '      full_doors: "mcp"',
                                '      mcp_measured: "2026-12-20"'], beta)
        check("a skill without mcp_measured gets no such field",
              not any("mcp_measured" in line for line in entry_of(rendered.text, "alpha")))
        again = gen.render(rendered.text, Path(root))
        check("a second render changes nothing", again.text == rendered.text and not again.problems)


def test_mcp_measured_without_an_mcp_door_never_reaches_the_manifest():
    for label, door, value in (("a quoted value on a workstation skill", "workstation",
                                'not "measured"'),
                               ("a valid date on a workstation skill", "workstation", "2026-12-20"),
                               ("a quoted value on an mcp skill", "mcp", 'not "measured"')):
        with TemporaryDirectory() as root:
            tree(root, [ALPHA, BETA])
            text = Path(root, ".claude/skill-manifest.yml").read_text()
            escaped = value.replace('"', '\\"')
            write(root, "skills/beta/SKILL.md", "---\nname: beta\ndescription: Beta.\n"
                  'metadata:\n  area: "builds"\n  title: "Beta"\n  router: "Do beta"\n'
                  f'  min_door: "{door}"\n  full_doors: "{door}"\n  mcp_measured: "{escaped}"\n'
                  "---\n\n# Beta\n" + CHECKS)
            rendered = gen.render(text, Path(root))
            check(f"refused, naming mcp_measured: {label}",
                  any("mcp_measured" in problem for problem in rendered.problems),
                  rendered.problems)
            check(f"the value is not written to the manifest: {label}",
                  value not in rendered.text and 'not \\"' not in rendered.text
                  and not any("mcp_measured" in line for line in entry_of(rendered.text, "beta")),
                  entry_of(rendered.text, "beta"))


def test_a_bad_door_value_is_reported_once_by_check():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        write(root, "skills/beta/SKILL.md", "---\nname: beta\ndescription: Beta.\n"
              'metadata:\n  area: "builds"\n  title: "Beta"\n  router: "Do beta"\n'
              '  min_door: "oops"\n  full_doors: "build"\n---\n' + CHECKS)
        code, out = index_run("--check", "--root", root)
        lines = [line for line in out.splitlines() if "oops" in line]
        check("--check fails on the bad door", code == 1, out)
        check("the bad door value is reported exactly once", len(lines) == 1, out)


def test_an_empty_mcp_measured_is_refused_without_an_mcp_door():
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        write(root, "skills/beta/SKILL.md", "---\nname: beta\ndescription: Beta.\n"
              'metadata:\n  area: "builds"\n  title: "Beta"\n  router: "Do beta"\n'
              '  min_door: "workstation"\n  full_doors: "workstation"\n  mcp_measured:\n'
              "---\n\n# Beta\n" + CHECKS)
        rendered = gen.render(text, Path(root))
        check("an empty mcp_measured on a skill with no mcp door is refused",
              any("mcp_measured" in problem for problem in rendered.problems), rendered.problems)
        check("an absent mcp_measured is still accepted",
              door_error({"min_door": "workstation", "full_doors": "workstation"}) is None)


def test_parity_check_accepts_the_output():
    with TemporaryDirectory() as root:
        index_tree(root)
        index_run("--root", root)
        result = analyze_agent_tooling.check_skill_index_parity(Path(root))
        check("analyze_agent_tooling's skill index parity passes on generated indexes",
              result.ok, result.detail)


# --- Org needs: the metadata key, the registry and the generated block ----------------------

GOOD_NEED = {"title": "the usage helper", "source": "the tools bundle", "basis": "derived",
             "look_for": [{"apex_class": "RLM_A", "from": "unpackaged/post_x"}]}
PLATFORM_NEED = {"title": "a license", "source": "the org's licenses", "basis": "measured",
                 "measured": "2026-12-23, 264, Enterprise scratch org",
                 "look_for": [{"license": "SomePsl"}]}


def org_tree(root, needs, declared='"use"', registry=None):
    """A throwaway index tree whose skill `s` declares `declared`, with a registry holding
    `needs` (or the raw text `registry`) and the file GOOD_NEED's class comes from."""
    index_tree(root, skills={})
    meta = ['area: "knowledge"', 'title: "S"', 'router: "R"', *DOORS_META]
    index_skill(root, "s", meta if declared is None else [*meta, f"org_needs: {declared}"])
    index_write(root, "unpackaged/post_x/classes/RLM_A.cls", "class RLM_A {}\n")
    text = json.dumps({"version": 1, "needs": needs}) if registry is None else registry
    if text is not None:
        index_write(root, gen.ORG_NEEDS, text)


def org_problems(root):
    return gen.render_indexes(Path(root)).problems


def test_org_needs_values():
    check("no key is None, which is not the same as none",
          gen.parse_org_needs({}) is None and gen.parse_org_needs({"org_needs": "none"}) == ())
    check("ids are read in the order written",
          gen.parse_org_needs({"org_needs": "qb-catalog,usage-tools"})
          == ("qb-catalog", "usage-tools"))
    for label, value in (("an empty value", ""), ("a space after the comma", "a, b"),
                         ("an upper-case id", "Usage"), ("none beside a need", "none,a"),
                         ("a repeated need", "a,a"), ("a trailing comma", "a,")):
        try:
            gen.parse_org_needs({"org_needs": value})
            error = None
        except ValueError as exc:
            error = str(exc)
        check(f"refused, naming org_needs: {label}", error and "org_needs" in error, error)
    with TemporaryDirectory() as root:
        org_tree(root, {}, declared="")
        check("an empty org_needs key is reported, not read as no key",
              any("org_needs" in p and "skills/s/SKILL.md" in p for p in org_problems(root)),
              org_problems(root))
    with TemporaryDirectory() as root:
        org_tree(root, {}, declared='"a, b"')
        code, out = index_run("--check", "--root", root)
        check("--check reports a bad value once, with the skill's path", code == 1
              and len([line for line in out.splitlines() if "'a, b'" in line]) == 1
              and "skills/s/SKILL.md: metadata org_needs" in out, out)


def test_org_needs_registry_shape():
    def need(**changes):
        return {key: value for key, value in {**GOOD_NEED, **changes}.items()
                if value is not None}

    def item(**fields):
        return need(look_for=[fields])

    cases = {
        "an unknown key": (need(flags=["utils"]), "unknown key"),
        "no title": (need(title=None), "`title`"),
        "a two-line source": (need(source="a\nb"), "`source`"),
        "an unknown basis": (need(basis="guessed"), "`basis`"),
        "measured without its details": (need(basis="measured"), "`measured`"),
        "measured details on a derived need": (need(measured="2026-12-23, 264, x"), "`measured`"),
        "an empty look_for": (need(look_for=[]), "`look_for`"),
        "an item that is not an object": (need(look_for=["RLM_A"]), "item 1 is not an object"),
        "two types in one item": (item(apex_class="A", flow="B"), "exactly one of"),
        "an unknown item key": (item(apex_class="A", flag="utils"), "exactly one of"),
        "no type at all": (item(**{"from": "unpackaged/post_x"}), "exactly one of"),
        "a name that is not an API name": (item(apex_class="A'; B"), "one API name"),
        "a field with no object": (item(field="Level__c"), "Object.Field"),
        "a record with no where": (item(record={"sobject": "Product2", "where": {}}),
                                   "record takes"),
        "a record value holding a quote": (
            item(record={"sobject": "Product2", "where": {"Name": "O'Brien"}}), "record takes"),
        "both from and scratch_feature": (
            item(apex_class="RLM_A", scratch_feature="X", **{"from": "unpackaged/post_x"}),
            "names both"),
        "a license said to come from a folder": (
            item(license="SomePsl", **{"from": "unpackaged/post_x"}), "no folder provides"),
        "an empty from": (item(apex_class="RLM_A", **{"from": ""}), "non-empty string"),
        "neither origin on a derived need": (item(apex_class="RLM_A"), 'basis "measured"'),
        "a repeated item": (need(look_for=GOOD_NEED["look_for"] * 2), "repeats an earlier item"),
    }
    for label, (entry, expected) in cases.items():
        with TemporaryDirectory() as root:
            org_tree(root, {"use": entry})
            before = skill_text(root)
            problems = org_problems(root)
            code, out = index_run("--root", root)
            check(f"refused, naming the need and the fault: {label}",
                  any(gen.ORG_NEEDS in p and "'use'" in p and expected in p for p in problems),
                  problems)
            check(f"nothing is written: {label}", code == 1 and skill_text(root) == before, out)
    files = {
        "text that is not JSON": ("{", "cannot be read"),
        "a need id written twice": ('{"version": 1, "needs": {"use": {}, "use": {}}}', "twice"),
        "another version": ('{"version": 2, "needs": {}}', '"version": 1'),
        "an extra top-level key": ('{"version": 1, "needs": {}, "flags": {}}', '"version": 1'),
        "needs as a list": ('{"version": 1, "needs": []}', '"version": 1'),
        "a version that is not the number 1": ('{"version": true, "needs": {}}', '"version": 1'),
    }
    for label, (text, expected) in files.items():
        with TemporaryDirectory() as root:
            org_tree(root, {}, registry=text)
            problems = org_problems(root)
            check(f"the file is refused whole: {label}",
                  [p for p in problems if gen.ORG_NEEDS in p and expected in p]
                  and not any("does not define" in p for p in problems), problems)
    for bad_id in ("Use", "none", "a_b"):
        with TemporaryDirectory() as root:
            org_tree(root, {bad_id: GOOD_NEED}, declared='"none"')
            check(f"a need id {bad_id!r} is refused",
                  any("not a usable id" in p for p in org_problems(root)), org_problems(root))
    with TemporaryDirectory() as root:
        org_tree(root, {"use": GOOD_NEED, "lic": PLATFORM_NEED}, declared='"use,lic"')
        check("a derived need with a folder and a measured platform need are accepted",
              org_problems(root) == [], org_problems(root))


def test_org_needs_come_from_where_they_say():
    def problems_for(look_for, extra=None, basis="derived"):
        with TemporaryDirectory() as root:
            org_tree(root, {"use": {**GOOD_NEED, "basis": basis, "look_for": [look_for]}})
            for rel, text in (extra or {}).items():
                index_write(root, rel, text)
            return org_problems(root)

    there = {"from": "unpackaged/post_x"}
    found = {
        "a class": ({"apex_class": "RLM_A", **there}, {}),
        "a class in a nested package folder": (
            {"apex_class": "RLM_B", "from": "force-app"},
            {"force-app/main/default/classes/RLM_B.cls": "x"}),
        "a flow": ({"flow": "RLM_F", **there}, {"unpackaged/post_x/flows/RLM_F.flow-meta.xml": "x"}),
        "a permission set": ({"permission_set": "RLM_P", **there},
                             {"unpackaged/post_x/permissionsets/RLM_P.permissionset-meta.xml": "x"}),
        "an object": ({"object": "RLM_O__c", **there},
                      {"unpackaged/post_x/objects/RLM_O__c/RLM_O__c.object-meta.xml": "x"}),
        "a field": ({"field": "Quote.RLM_L__c", **there},
                    {"unpackaged/post_x/objects/Quote/fields/RLM_L__c.field-meta.xml": "x"}),
        "a record": ({"record": {"sobject": "Product2", "where": {"StockKeepingUnit": "QB-DB"}},
                      "from": "data/plan"},
                     {"data/plan/Product2.csv": "\ufeffName,StockKeepingUnit\nDb,QB-DB\n"}),
        "a scratch feature": ({"license": "SomePsl", "scratch_feature": "SomeFeature"},
                              {"orgs/throwaway-shape.json": '{"features": ["Other", "SomeFeature"]}',
                               "orgs/throwaway-notes.md": "not JSON"}),
    }
    for label, (look_for, extra) in found.items():
        check(f"accepted when the file is there: {label}", problems_for(look_for, extra) == [],
              problems_for(look_for, extra))
    missing = {
        "a class the folder does not hold": ({"apex_class": "RLM_Gone", **there}, {},
                                             "no classes/RLM_Gone.cls under unpackaged/post_x/"),
        "a class file outside a classes folder": (
            {"apex_class": "RLM_B", **there}, {"unpackaged/post_x/RLM_B.cls": "x"},
            "no classes/RLM_B.cls"),
        "a flow under another folder": (
            {"flow": "RLM_F", **there}, {"unpackaged/post_y/flows/RLM_F.flow-meta.xml": "x"},
            "no flows/RLM_F.flow-meta.xml"),
        "a field on another object": (
            {"field": "Quote.RLM_L__c", **there},
            {"unpackaged/post_x/objects/Order/fields/RLM_L__c.field-meta.xml": "x"},
            "no objects/Quote/fields/RLM_L__c.field-meta.xml"),
        "a folder that does not exist": ({"apex_class": "RLM_A", "from": "unpackaged/post_gone"},
                                         {}, "is not a folder of this repository"),
        "a folder path that climbs out": ({"apex_class": "RLM_A", "from": "../elsewhere"}, {},
                                          "inside the repository"),
        "a record with no CSV": (
            {"record": {"sobject": "Product2", "where": {"StockKeepingUnit": "QB-DB"}}, **there},
            {}, "unpackaged/post_x/Product2.csv does not exist"),
        "a record whose value is in no row": (
            {"record": {"sobject": "Product2", "where": {"StockKeepingUnit": "QB-DB"}},
             "from": "data/plan"},
            {"data/plan/Product2.csv": "Name,StockKeepingUnit\nQB-DB,QB-OTHER\n"}, "has no row"),
        "a record whose two values sit in different rows": (
            {"record": {"sobject": "Product2", "where": {"Name": "Db", "Family": "Sw"}},
             "from": "data/plan"},
            {"data/plan/Product2.csv": "Name,Family\nDb,Hw\nApi,Sw\n"}, "has no row"),
        "a scratch feature in no org definition": (
            {"license": "SomePsl", "scratch_feature": "SomeFeature"},
            {"orgs/throwaway-shape.json": '{"features": ["SomeFeatureExtra"]}'},
            "is in no org definition under orgs/"),
    }
    for label, (look_for, extra, expected) in missing.items():
        problems = problems_for(look_for, extra)
        check(f"refused, saying what is missing: {label}",
              any("'use' look_for item 1" in p and expected in p for p in problems), problems)
    for label, order in (("after", (0, 1)), ("before", (1, 0))):
        items = [{"apex_class": "RLM_F", "from": "features"},
                 {"license": "SomePsl", "scratch_feature": "SomeFeature"}]
        with TemporaryDirectory() as root:
            org_tree(root, {"use": {**GOOD_NEED, "look_for": [items[i] for i in order]}})
            index_write(root, "features/classes/RLM_F.cls", "class RLM_F {}\n")
            index_write(root, "orgs/throwaway-shape.json", '{"features": ["SomeFeature"]}')
            check(f"a folder named features is found when a scratch feature is checked {label} it",
                  org_problems(root) == [], org_problems(root))
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    with TemporaryDirectory() as root:
        org_tree(root, {"use": {**GOOD_NEED, "look_for": [{"apex_class": "RLM_Ignored", **there}]}})
        index_write(root, "unpackaged/post_x/classes/RLM_Ignored.cls", "x")
        subprocess.run(["git", "init", "-q", root], check=True, env=env)
        check("in a work tree, a file git does not ignore counts", org_problems(root) == [],
              org_problems(root))
        index_write(root, os.path.join(".git", "info", "exclude"), "RLM_Ignored.cls\n")
        check("in a work tree, a file git ignores does not count",
              any("no classes/RLM_Ignored.cls" in p for p in org_problems(root)),
              org_problems(root))


def test_org_needs_and_the_skills_that_name_them():
    with TemporaryDirectory() as root:
        org_tree(root, {"use": GOOD_NEED}, declared='"use,other"')
        before = skill_text(root)
        code, out = index_run("--root", root)
        check("an id the registry does not define is reported with the skill's path",
              code == 1 and "skills/s/SKILL.md: metadata org_needs names 'other'" in out
              and "name an id that it defines" in out, out)
        check("and nothing is written", skill_text(root) == before
              and "org_needs" not in index_read(root, ".claude/skill-manifest.yml"), out)
    with TemporaryDirectory() as root:
        org_tree(root, {}, declared='"use"', registry=None)
        os.remove(Path(root, gen.ORG_NEEDS))
        check("with no registry file every declared id is undefined",
              any("names 'use'" in p for p in org_problems(root)), org_problems(root))
    with TemporaryDirectory() as root:
        org_tree(root, {"use": GOOD_NEED, "spare": GOOD_NEED})
        problems = org_problems(root)
        check("a registry need no skill names is reported",
              any("need 'spare' is named by no skill" in p for p in problems)
              and not any("'use' is named" in p for p in problems), problems)
        index_skill(root, "broken", ['area: "knowledge"', 'title: "B"'])
        problems = org_problems(root)
        check("but not while a skill cannot be read, since it may be the one that names it",
              any("skills/broken/SKILL.md" in p for p in problems)
              and not any("named by no skill" in p for p in problems), problems)
    with TemporaryDirectory() as root:
        org_tree(root, {}, declared=None)
        os.remove(Path(root, gen.ORG_NEEDS))
        code, out = index_run("--root", root)
        check("a tree with no registry and no declaration is untouched by all this",
              code == 0 and gen.ORG_NEEDS_BEGIN not in skill_text(root), out)


def writer(root, skill_id, *meta):
    index_skill(root, skill_id, ['area: "knowledge"', 'title: "W"', 'router: "R"', *DOORS_META,
                                 'writes_org: "true"', *meta],
                body=CHECKS + "\n### Org read-back\n\n- query, wait, compare\n")


def test_org_needs_are_required_of_a_skill_that_writes():
    with TemporaryDirectory() as root:
        org_tree(root, {}, declared=None)
        writer(root, "w")
        before = index_read(root, "skills/w/SKILL.md")
        code, out = index_run("--root", root)
        lines = [line for line in out.splitlines() if "skills/w/SKILL.md" in line]
        check("a skill that writes to an org and declares no org_needs is refused in one line "
              "that names the skill, the registry and \"none\"",
              code == 1 and len(lines) == 1 and "metadata org_needs is missing" in lines[0]
              and gen.ORG_NEEDS in lines[0] and '"none"' in lines[0], out)
        check("and nothing is written", index_read(root, "skills/w/SKILL.md") == before
              and "- id: w" not in index_read(root, ".claude/skill-manifest.yml"), out)
        code, out = index_run("--check", "--root", root)
        check("--check refuses it too", code == 1 and "skills/w/SKILL.md: metadata org_needs is "
              "missing" in out, out)
        check("a skill that does not write (s, in the same tree) may leave the key off",
              not any("skills/s/SKILL.md" in p for p in org_problems(root)), org_problems(root))
        index_skill(root, "w", ['area: "knowledge"', 'title: "W"', 'router: "R"', *DOORS_META,
                                'writes_org: "true"'])
        check("a skill that lacks both the key and its Org read-back hears about both",
              [("Org read-back" in p, "org_needs is missing" in p) for p in org_problems(root)]
              == [(True, False), (False, True)], org_problems(root))
        writer(root, "w", 'org_needs: "none"')
        code, out = index_run("--root", root)
        check("the same skill with \"none\" passes", code == 0 and "[ERROR]" not in out, out)
    with TemporaryDirectory() as root:
        org_tree(root, {"use": GOOD_NEED}, declared=None)
        writer(root, "w")
        problems = org_problems(root)
        check("a skill refused for the missing key does not also bring the line on a need no "
              "skill names: it may be the one that needs it",
              len(problems) == 1 and "skills/w/SKILL.md" in problems[0], problems)
        writer(root, "w", 'org_needs: "use"')
        check("with the need declared there is no problem", org_problems(root) == [],
              org_problems(root))
    with TemporaryDirectory() as root:
        org_tree(root, {}, declared=None)
        writer(root, "late")
        writer(root, "other")
        real = gen.ORG_NEEDS_NOT_DECLARED_YET
        gen.ORG_NEEDS_NOT_DECLARED_YET = frozenset({"late"})
        try:
            problems = org_problems(root)
        finally:
            gen.ORG_NEEDS_NOT_DECLARED_YET = real
        check("a skill named as an exception passes without the key, and only that one",
              [p.split(":")[0] for p in problems] == ["skills/other/SKILL.md"], problems)


def test_a_comment_does_not_hide_a_key():
    for indent in ("", "  ", "      "):
        for label, key, text in (
                ("writes_org", 'writes_org: "true"', "org_needs is missing"),
                ("an unknown org_needs id", 'org_needs: "unknown-id"', "names 'unknown-id'")):
            with TemporaryDirectory() as root:
                org_tree(root, {}, declared=None)
                index_skill(root, "w", ['area: "knowledge"', 'title: "W"', 'router: "R"',
                                        *DOORS_META, "@", key])
                page = Path(root, "skills/w/SKILL.md")
                page.write_text(page.read_text(encoding="utf-8").replace("  @\n", f"{indent}# note\n"),
                                encoding="utf-8")
                for mode in ((), ("--check",)):
                    code, out = index_run(*mode, "--root", root)
                    check(f"{label} under a comment with {len(indent)} spaces before it is still read "
                          f"({mode or 'write'})", code == 1 and text in out, (code, out))
    for indent in ("\t", "  \t"):  # YAML refuses a tab there, so the parser does too
        with TemporaryDirectory() as root:
            org_tree(root, {}, declared=None)
            index_skill(root, "w", ['area: "knowledge"', 'title: "W"', 'router: "R"', *DOORS_META, "@"])
            page = Path(root, "skills/w/SKILL.md")
            page.write_text(page.read_text(encoding="utf-8").replace("  @\n", f"{indent}# note\n"),
                            encoding="utf-8")
            for mode in ((), ("--check",)):
                code, out = index_run(*mode, "--root", root)
                check(f"a comment after {indent!r} is refused ({mode or 'write'})",
                      code == 1 and "'# note' under `metadata:` is not a one-line" in out, (code, out))


def test_the_org_needs_exception_is_still_needed():
    done = []
    for skill_id in sorted(gen.ORG_NEEDS_NOT_DECLARED_YET):
        page = Path(HERE).parent / "skills" / skill_id / "SKILL.md"
        meta = gen.skill_metadata(page) if page.is_file() else {}
        if meta.get("writes_org") != "true" or "org_needs" in meta:
            done.append(skill_id)
    check("every skill in ORG_NEEDS_NOT_DECLARED_YET still writes to an org without the key; "
          "take one listed here out of that set in scripts/ai/generate_skill_manifest.py",
          done == [], done)
    check("no skill is let off: the exceptions do not come back",
          not gen.ORG_NEEDS_NOT_DECLARED_YET, gen.ORG_NEEDS_NOT_DECLARED_YET)


BLOCK_NEEDS = {
    "tools": {"title": "the usage helpers", "source": "the tools bundle and the core metadata",
              "basis": "measured", "measured": "2026-12-23, 264, Enterprise scratch org",
              "look_for": [{"apex_class": "RLM_A", "from": "unpackaged/post_x"},
                           {"flow": "RLM_F", "from": "force-app"},
                           {"apex_class": "RLM_B", "from": "unpackaged/post_x"},
                           {"field": "Quote.RLM_L__c", "from": "unpackaged/post_x"}]},
    "data": {"title": "sample | products", "source": "the sample data", "basis": "derived",
             "look_for": [{"record": {"sobject": "Product2",
                                      "where": {"StockKeepingUnit": "QB-DB", "Family": "Software"}},
                           "from": "data/plan"}]},
    "lic": {"title": "a license", "source": "the org's licenses", "basis": "measured",
            "measured": "2026-12-23, 264, Enterprise scratch org",
            "look_for": [{"license": "SomePsl", "scratch_feature": "SomeFeature"},
                         {"object": "Promotion"}, {"flow": "RLM_G", "from": "force-app"},
                         {"flow": "RLM_F", "from": "force-app"},
                         {"permission_set": "RLM_P", "scratch_feature": "OtherFeature"}]},
}
BLOCK_FILES = {
    "unpackaged/post_x/classes/RLM_B.cls": "x",
    "unpackaged/post_x/objects/Quote/fields/RLM_L__c.field-meta.xml": "x",
    "force-app/main/default/flows/RLM_F.flow-meta.xml": "x",
    "force-app/main/default/flows/RLM_G.flow-meta.xml": "x",
    "data/plan/Product2.csv": "StockKeepingUnit,Family\nQB-DB,Software\n",
    "orgs/throwaway-shape.json": '{"features": ["SomeFeature", "OtherFeature"]}',
}
BLOCK_ROWS = [
    "| a license | `SELECT DeveloperName FROM PermissionSetLicense WHERE DeveloperName = "
    "'SomePsl'` and `SELECT QualifiedApiName FROM EntityDefinition WHERE QualifiedApiName = "
    "'Promotion'` and `SELECT ApiName, IsActive FROM FlowDefinitionView WHERE ApiName IN "
    "('RLM_G','RLM_F')` and `SELECT Name FROM PermissionSet WHERE Name = 'RLM_P'` | 1 row, and "
    "1 row, and 2 rows, each with `IsActive` true, and 1 row | Revenue Cloud Base Foundations: "
    "the org's licenses (`force-app`); a scratch org gets it from the scratch features "
    "`SomeFeature`, `OtherFeature` |",
    "| the usage helpers | `SELECT Name FROM ApexClass WHERE Name IN ('RLM_A','RLM_B')` and "
    "`SELECT ApiName, IsActive FROM FlowDefinitionView WHERE ApiName = 'RLM_F'` and `SELECT "
    "QualifiedApiName FROM FieldDefinition WHERE EntityDefinition.QualifiedApiName = 'Quote' "
    "AND QualifiedApiName = 'RLM_L__c'` | 2 rows, and 1 row with `IsActive` true, and 1 row | "
    "Revenue Cloud Base Foundations: the tools bundle and the core metadata "
    "(`unpackaged/post_x`, `force-app`) |",
    "| sample \\| products | `SELECT Id FROM Product2 WHERE StockKeepingUnit = 'QB-DB' AND "
    "Family = 'Software'` | at least 1 row; not measured on an org | Revenue Cloud Base Foundations: the sample data "
    "(`data/plan`) |",
]


def block_tree(root, declared='"lic,tools,data"', body=None):
    """org_tree with the registry holding the BLOCK_NEEDS that `declared` names."""
    named = declared.strip('"').split(",")
    org_tree(root, {key: need for key, need in BLOCK_NEEDS.items() if key in named},
             declared=declared)
    for rel, text in BLOCK_FILES.items():
        index_write(root, rel, text)
    if body is not None:
        head = skill_text(root).split("# X\n")[0]
        index_write(root, "skills/s/SKILL.md", head + body + CHECKS)


ORG_FILE = "skills/s/references/org-needs.md"
POINTED = (f"{gen.NEEDS_BEGIN}\n{NEEDS_WS}\n\n**Org needs:** run the queries in "
           f"[org-needs.md](references/org-needs.md) before the first command.\n{gen.NEEDS_END}\n")


def test_org_needs_file():
    with TemporaryDirectory() as root:
        block_tree(root, body="# S\n\nIntro.\n")
        without = skill_text(root)
        code, out = index_run("--root", root)
        text = skill_text(root)
        lines = index_read(root, ORG_FILE).split("\n")
        check("the run succeeds and says which files changed",
              code == 0 and "skills/s/SKILL.md: Needs region updated" in out
              and f"{ORG_FILE}: org needs file updated" in out, out)
        check("the body gets one pointer line, inside the Needs region after a blank line, and "
              "nothing else",
              text == without.replace("# S\n", f"# S\n\n{POINTED}"), text)
        check("the pointer is a link a client can follow from the skill's folder",
              "](references/org-needs.md)" in text and Path(root, ORG_FILE).is_file())
        check("the file is a heading, then the block between its markers, and ends with a newline",
              lines[:3] == ["# Org needs", "", gen.ORG_NEEDS_BEGIN]
              and lines[-2:] == [gen.ORG_NEEDS_END, ""]
              and lines[3].startswith("This skill's commands and scripts read, call or depend"),
              "\n".join(lines))
        check("one row per need in the order declared; one query per named type, in the order "
              "first seen; several names share an IN list",
              lines[5:-4] == ["| Need | Query | When present | Where it comes from |",
                              "|---|---|---|---|", *BLOCK_ROWS], "\n".join(lines))
        check("it ends with what to do when a need is not met, and what a met need proves",
              lines[-3].startswith("Fewer rows than shown, or `IsActive` false: the need is not met.")
              and "A query that fails: could not tell" in lines[-3]
              and lines[-3].endswith("not that the skill will work."), lines[-3])
        check("it stays clear of the phrases a Needs line uses for doors",
              not any(word in "\n".join(lines) for word in ("To run every step",
                                                            "To read and plan")), lines)
        check("only the row of a derived need says it was not measured",
              [row.split(" | ")[2].endswith("; not measured on an org") for row in lines[7:10]]
              == [False, False, True], lines[7:10])
        manifest = index_read(root, ".claude/skill-manifest.yml")
        check("the manifest entry carries the key after the doors",
              '      full_doors: "workstation"\n      org_needs: "lic,tools,data"\n' in manifest,
              manifest)
        check("and lists the file as a sub-file in the run that writes it",
              f"      sub_skills:\n        - {ORG_FILE}\n" in manifest, manifest)
        check("a second run changes nothing", index_run("--root", root)[0] == 0
              and skill_text(root) == text and index_read(root, ORG_FILE) == "\n".join(lines)
              and index_read(root, ".claude/skill-manifest.yml") == manifest
              and index_run("--check", "--root", root)[0] == 0)

        index_write(root, ORG_FILE, "\n".join(lines).replace("'RLM_A','RLM_B'", "'RLM_OLD'"))
        code, out = index_run("--check", "--root", root)
        check("--check reports a file that was edited by hand", code == 1
              and f"{ORG_FILE}: org needs file is out of date" in out
              and "+| the usage helpers" in out, out)
        check("and a run puts it back", index_run("--root", root)[0] == 0
              and index_read(root, ORG_FILE) == "\n".join(lines))
        index_write(root, "skills/s/SKILL.md", text.replace("**Org needs:** run", "**Org needs:** skip"))
        code, out = index_run("--check", "--root", root)
        check("--check reports a pointer that was edited by hand, and a run puts it back",
              code == 1 and "skills/s/SKILL.md: Needs region is out of date" in out
              and index_run("--root", root)[0] == 0 and skill_text(root) == text, out)

        os.remove(Path(root, ORG_FILE))
        code, out = index_run("--check", "--root", root)
        check("--check reports a file that is gone, and the manifest still lists it where it was",
              code == 1 and f"{ORG_FILE}: org needs file is out of date" in out
              and "skill list is out of date" not in out, out)
        check("and a run writes it again", index_run("--root", root)[0] == 0
              and index_read(root, ORG_FILE) == "\n".join(lines)
              and index_read(root, ".claude/skill-manifest.yml") == manifest)

        index_write(root, "skills/s/SKILL.md", text.replace('"lic,tools,data"', '"none"'))
        code, out = index_run("--root", root)
        check("a skill that stops naming its needs leaves them unnamed, which is refused",
              code == 1 and "named by no skill" in out and skill_text(root).count(POINTED) == 1,
              out)
        index_write(root, gen.ORG_NEEDS, '{"version": 1, "needs": {}}')
        before = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
        code, out = index_run("--root", root)
        check('with "none" the file it left behind is refused by path, and nothing is written: '
              "the generator deletes nothing",
              code == 1 and f"[ERROR] {ORG_FILE}: this skill declares no org need" in out
              and "delete it" in out and Path(root, ORG_FILE).is_file()
              and (skill_text(root), index_read(root, ".claude/skill-manifest.yml")) == before,
              out)
        os.remove(Path(root, ORG_FILE))
        code, out = index_run("--root", root)
        manifest = index_read(root, ".claude/skill-manifest.yml")
        check('once it is deleted, "none" takes the pointer out of the Needs region and the file '
              "out of the manifest, and reaches the manifest",
              code == 0 and skill_text(root)
              == without.replace('"lic,tools,data"', '"none"').replace(
                  "# S\n", f"# S\n\n{gen.NEEDS_BEGIN}\n{NEEDS_WS}\n{gen.NEEDS_END}\n")
              and '      org_needs: "none"\n' in manifest and "org-needs.md" not in manifest,
              skill_text(root) + manifest)
        index_write(root, "skills/s/SKILL.md", "\n".join(
            line for line in text.split("\n") if not line.startswith("  org_needs:")))
        os.remove(Path(root, gen.ORG_NEEDS))
        code, out = index_run("--root", root)
        check("dropping the key removes the pointer and the manifest field",
              code == 0 and "**Org needs:**" not in skill_text(root)
              and not Path(root, ORG_FILE).exists()
              and "org_needs" not in index_read(root, ".claude/skill-manifest.yml"), out)
    with TemporaryDirectory() as root:
        block_tree(root, declared='"data"')
        index_write(root, "skills/s/references/other.md", "other\n")
        index_write(root, "skills/s/references/zebra.md", "[zed](../../zed/SKILL.md)\n")
        index_skill(root, "zed", ['area: "knowledge"', 'title: "Z"', 'router: "R"'])
        code, out = index_run("--root", root)
        manifest = index_read(root, ".claude/skill-manifest.yml")
        check("the file is listed in path order among the skill's other sub-files, and the links "
              "of those still count",
              code == 0 and "        - skills/s/references/org-needs.md\n"
              "        - skills/s/references/other.md\n        - skills/s/references/zebra.md\n"
              "      related_skills:\n        - zed\n" in manifest, out + manifest)
        os.remove(Path(root, ORG_FILE))
        code, out = index_run("--check", "--root", root)
        check("with the file gone the manifest still lists it first, where it was: only the "
              "file is out of date",
              code == 1 and f"{ORG_FILE}: org needs file is out of date" in out
              and "skill list is out of date" not in out, out)
        check("and a run writes the file and leaves the manifest as it was",
              index_run("--root", root)[0] == 0 and Path(root, ORG_FILE).is_file()
              and index_read(root, ".claude/skill-manifest.yml") == manifest)
        listed = "      sub_skills:\n        - skills/s/references/org-needs.md\n"
        index_write(root, ".claude/skill-manifest.yml", manifest.replace(
            listed, listed.replace("sub_skills", "auto_generated_subfiles") + "      sub_skills:\n"))
        code, out = index_run("--root", root)
        manifest = index_read(root, ".claude/skill-manifest.yml")
        check("an entry that lists the file as generated keeps it out of its sub-files",
              code == 0 and "      auto_generated_subfiles:\n"
              "        - skills/s/references/org-needs.md\n      sub_skills:\n"
              "        - skills/s/references/other.md\n" in manifest
              and manifest.count("org-needs.md") == 1
              and index_run("--check", "--root", root)[0] == 0, out + manifest)
    with TemporaryDirectory() as root:
        block_tree(root, declared='"data"')
        notes = ("# My own notes on org needs\n\nThe generated file has a `<!-- BEGIN GENERATED: "
                 "org needs -->` line.\n<!-- BEGIN GENERATED: org needs-summary -->\n")
        index_write(root, ORG_FILE, notes)
        before = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
        code, out = index_run("--root", root)
        check("a file of that name the generator did not write is refused, not written over, "
              "even when it names the marker inside a line or starts another marker with it",
              code == 1 and f"[ERROR] {ORG_FILE}: is not a generated org needs file" in out
              and "rename it" in out and index_read(root, ORG_FILE) == notes
              and (skill_text(root), index_read(root, ".claude/skill-manifest.yml")) == before,
              out)
    with TemporaryDirectory() as root:
        org_tree(root, {}, declared=None)
        index_write(root, ORG_FILE, "# My own notes on org needs\n")
        code, out = index_run("--root", root)
        check("and so is one in a skill with no org_needs key",
              code == 1 and f"[ERROR] {ORG_FILE}: this skill declares no org need" in out, out)
    with TemporaryDirectory() as root:
        block_tree(root, declared='"data"')
        index_write(root, ORG_FILE, "# Org needs\n\n<!-- BEGIN GENERATED: org needs (older "
                                    "words) -->\nOLD\n<!-- END GENERATED: org needs -->\n")
        code, out = index_run("--root", root)
        check("a file whose BEGIN marker has other words is still the generator's, and is "
              "rewritten",
              code == 0 and "OLD" not in index_read(root, ORG_FILE)
              and gen.ORG_NEEDS_BEGIN in index_read(root, ORG_FILE), out)
    bare = "<!-- BEGIN GENERATED: org needs -->"
    for label, notes in {
            "in a backtick fence": f"# Mine\n\n```\n{bare}\nexample\n{gen.ORG_NEEDS_END}\n```\n",
            "in a tilde fence": f"# Mine\n\n~~~text\n{gen.ORG_NEEDS_BEGIN}\n~~~\n\nMy notes.\n",
            "in a longer fence that holds a shorter one":
                f"# Mine\n\n````\n```\n{bare}\n```\n````\n",
            "in a fence under a list item": f"# Mine\n\n- Like this:\n\n  ```\n{bare}\n  ```\n",
            "in a fence whose closer a looser reader would see early":
                f"# Mine\n\n```\n \t```\n{bare}\n```\n",
            "in a fenced block that looks like front matter":
                f"---\n\n```yaml\n---\nname: x\n---\n{bare}\n```\n",
            "in a fence after a byte-order mark": f"\ufeff```\n{bare}\n```\n",
            "in a fence after a lone carriage return": f"# Mine\n\ntext\r```\n{bare}\n```\n",
            "in an HTML comment": f"# Mine\n\n<!--\n{bare}\n-->\n",
            "on a line of its own, lower down": f"# Mine\n\nMy notes.\n\n{bare}\nx\n",
            "on the third line with no heading above": f"Mine\n\n{bare}\n",
            "on the second line": f"# Mine\n{bare}\n",
            "on the third line with my own words after it": f"# Mine\n\n{bare} and my notes\n",
            "on the third line with a comment of my own after it":
                "# Mine\n\n<!-- BEGIN GENERATED: org needs (old) --> <!-- hand-kept (do not "
                "regenerate) -->\nMy notes.\n",
            "on the third line with a carriage return inside its brackets":
                "# Mine\n\n<!-- BEGIN GENERATED: org needs (\r```\rx) -->\n```\n",
            "on the third line under a second-level heading": f"## Mine\n\n{bare}\n",
            "on the third line in a fence a lone carriage return opened on the first":
                f"# Mine\r```\n\n{bare}\n```\n",
            "after two line-separator characters, which are not line ends here":
                f"# Mine\u2028\u2028{bare}\n",
            "on the third line with text, not a blank line, above it": f"# Mine\nx\n{bare}\n",
            }.items():
        with TemporaryDirectory() as root:
            block_tree(root, declared='"data"')
            index_write(root, ORG_FILE, notes)
            before = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
            code, out = index_run("--root", root)
            check(f"a person's file with the marker {label} is refused and left byte for byte",
                  code == 1 and f"[ERROR] {ORG_FILE}: is not a generated org needs file" in out
                  and index_read(root, ORG_FILE) == notes
                  and (skill_text(root), index_read(root, ".claude/skill-manifest.yml")) == before,
                  out)
    for label, opening in {"the generator's own heading": "# Org needs\n\n",
                           "another heading, in a CRLF copy": "# Was renamed\r\n\r\n"}.items():
        with TemporaryDirectory() as root:
            block_tree(root, declared='"data"')
            eol = "\r\n" if "\r" in opening else "\n"
            index_write(root, ORG_FILE, f"{opening}{bare}{eol}OLD and hand notes{eol}")
            code, out = index_run("--root", root)
            check(f"a file that opens as a generated one does is the generator's, whatever "
                  f"follows, and is rewritten whole: {label}",
                  code == 0 and index_read(root, ORG_FILE).split("\n")[:3]
                  == ["# Org needs", "", gen.ORG_NEEDS_BEGIN]
                  and "OLD" not in index_read(root, ORG_FILE)
                  and index_run("--check", "--root", root)[0] == 0, out)
    with TemporaryDirectory() as root:
        block_tree(root, declared='"data"')
        index_run("--root", root)
        router = index_read(root, "skills/README.md")
        index_write(root, "skills/README.md", f"```\n{gen.BEGIN}\n{gen.END}\n```\n\n" + router)
        before = index_read(root, "skills/README.md")
        code, out = index_run("--root", root)
        check("in an index file every line counts: a fenced copy of the markers is refused as "
              "a repeat, and nothing is written",
              code == 1 and "skills/README.md: needs exactly one" in out
              and "(found 2 and 2)" in out and index_read(root, "skills/README.md") == before,
              out)
    with TemporaryDirectory() as root:
        block_tree(root, declared='"data"')
        Path(root, ORG_FILE).mkdir(parents=True)
        before = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
        code, out = index_run("--root", root)
        check("a path of that name that cannot be read as a file is reported, not taken as "
              "missing, and nothing is written",
              code == 1 and f"[ERROR] {ORG_FILE} cannot be read" in out
              and (skill_text(root), index_read(root, ".claude/skill-manifest.yml")) == before,
              out)
    with TemporaryDirectory() as root:
        import subprocess
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q", root], check=True, env=env)
        block_tree(root, declared='"data"')
        code, out = index_run("--root", root)
        check("inside a git work tree one run writes the file and lists it, and a check is clean",
              code == 0 and Path(root, ORG_FILE).is_file()
              and f"        - {ORG_FILE}\n" in index_read(root, ".claude/skill-manifest.yml")
              and index_run("--check", "--root", root)[0] == 0, out)


def test_org_needs_text_that_no_file_can_hold():
    lone = "\\ud800"  # as JSON source: an escape for half of a surrogate pair
    places = {
        "a title": json.dumps({"version": 1, "needs": {"use": GOOD_NEED}}).replace(
            "the usage helper", f"the usage {lone} helper"),
        "a record value": json.dumps({"version": 1, "needs": {"use": {
            **GOOD_NEED, "look_for": [{"record": {"sobject": "Product2", "where": {"Name": "N"}},
                                       "from": "unpackaged/post_x"}]}}}).replace('"N"', f'"{lone}"'),
        "a key": json.dumps({"version": 1, "needs": {"use": GOOD_NEED}}).replace(
            '"source"', f'"{lone}"'),
    }
    for label, registry in places.items():
        with TemporaryDirectory() as root:
            org_tree(root, None, registry=registry)
            before = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
            code, out = index_run("--root", root)
            check(f"an unpaired surrogate escape in {label} is refused by name",
                  code == 1 and "holds text that is not valid UTF-8" in out, out)
            check(f"and nothing is written: {label}",
                  (skill_text(root), index_read(root, ".claude/skill-manifest.yml")) == before)


def test_writes_are_all_or_nothing():
    def leftovers(root):
        return sorted(p.name for p in Path(root).rglob("*generated-tmp*"))

    with TemporaryDirectory() as root:
        index_write(root, "a.txt", "old a\n")
        index_write(root, "sub/b.txt", "old b\n")
        os.chmod(Path(root, "a.txt"), 0o640)
        try:
            gen.write_all(Path(root), [("a.txt", "new a\n"), ("sub/b.txt", "\ud800")])
        except UnicodeEncodeError:
            check("a text that does not encode raises before any file is touched",
                  index_read(root, "a.txt") == "old a\n" and index_read(root, "sub/b.txt") == "old b\n"
                  and leftovers(root) == [], leftovers(root))
        else:
            check("a text that does not encode raises before any file is touched", False)
        gen.write_all(Path(root), [("a.txt", "new a\r\n"), ("sub/b.txt", "new b\n")])
        check("every output is written, bytes as given, with the file's permissions kept",
              index_read(root, "a.txt") == "new a\r\n" and index_read(root, "sub/b.txt") == "new b\n"
              and Path(root, "a.txt").stat().st_mode & 0o777 == 0o640 and leftovers(root) == [],
              leftovers(root))
    with TemporaryDirectory() as root:
        block_tree(root, body="# S\n\nIntro.\n")
        before = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
        real, calls = gen._stage, []

        def fails_on_the_second(temp, target, data):
            calls.append(target.name)
            if len(calls) == 2:
                raise OSError("no space left on device")
            real(temp, target, data)

        gen._stage = fails_on_the_second
        try:
            code, out = index_run("--root", root)
        finally:
            gen._stage = real
        check("a file that cannot be staged stops the run, which says nothing was written",
              code == 1 and "[ERROR] Nothing written: no space left on device" in out
              and "updated" not in out and len(calls) == 2, out)
        check("and the skill file and the manifest are as they were, with no temporary file and "
              "no org needs file left",
              (skill_text(root), index_read(root, ".claude/skill-manifest.yml")) == before
              and leftovers(root) == [] and not Path(root, ORG_FILE).exists(), leftovers(root))
        code, out = index_run("--root", root)
        after = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
        check("the same run without the failure writes both, so the failed one had both to write",
              code == 0 and after[0] != before[0] and after[1] != before[1], out)
    with TemporaryDirectory() as root:
        block_tree(root, body="# S\n\nIntro.\n")
        before = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
        real, moved = os.replace, []

        def fails_on_the_second(temp, target):
            moved.append(Path(target).name)
            if len(moved) == 2:
                raise OSError("operation not permitted")
            real(temp, target)

        gen.os.replace = fails_on_the_second
        try:
            code, out = index_run("--root", root)
        finally:
            gen.os.replace = real
        partly = skill_text(root), index_read(root, ".claude/skill-manifest.yml")
        check("a file that cannot be replaced stops the run, which names what was replaced and "
              "what was not, and does not say nothing was written",
              code == 1 and "Nothing written" not in out and "updated" not in out
              and "[ERROR] operation not permitted. Replaced: .claude/skill-manifest.yml. "
                  f"Not replaced: AGENTS.md, skills/README.md, skills/s/SKILL.md, {ORG_FILE}. " in out
              and "may be out of step until the next run" in out and len(moved) == 2, out)
        check("the first file is replaced, the second is as it was, neither is empty and no "
              "temporary file is left",
              partly[1] != before[1] and partly[0] == before[0] and all(partly)
              and leftovers(root) == [], leftovers(root))
        code, out = index_run("--root", root)
        check("the next run finishes it, and a check then finds every file current",
              code == 0 and skill_text(root) == after[0] and Path(root, ORG_FILE).is_file()
              and index_read(root, ".claude/skill-manifest.yml") == after[1]
              and index_run("--check", "--root", root)[0] == 0, out)


def test_org_needs_edge_cases():
    markup = {**PLATFORM_NEED,
              "title": "a `tick`, <!-- a comment --> and <script>x</script>",
              "source": f"{gen.ORG_NEEDS_END} then {gen.NEEDS_BEGIN}"}
    with TemporaryDirectory() as root:
        org_tree(root, {"use": markup})
        code, _ = index_run("--root", root)
        lines = index_read(root, ORG_FILE).split("\n")
        check("markup and marker text in a title or source stay inside the need's one row",
              code == 0 and lines[7].startswith(f"| {markup['title']} | `SELECT ")
              and lines[7].endswith(f"| {markup['source']} |") and lines[8] == ""
              and lines[10] == gen.ORG_NEEDS_END, "\n".join(lines))
        check("and a second run reads that file back and changes nothing",
              index_run("--root", root)[0] == 0
              and index_read(root, ORG_FILE) == "\n".join(lines)
              and index_run("--check", "--root", root)[0] == 0)
    with TemporaryDirectory() as root:
        block_tree(root, declared='"data"', body="# S\r\n\r\nIntro.\r\n")
        index_run("--root", root)
        text = skill_text(root)
        check("a CRLF file gets a CRLF pointer",
              f"{gen.NEEDS_BEGIN}\r\n{NEEDS_WS}\r\n\r\n**Org needs:** run" in text
              and f"first command.\r\n{gen.NEEDS_END}\r\n\r\nIntro." in text
              and "\n" not in text[text.index("# S"):text.index("Intro.")].replace("\r\n", ""),
              repr(text))
        check("and a second run changes nothing", index_run("--root", root)[0] == 0
              and skill_text(root) == text)
    with TemporaryDirectory() as root:
        index_tree(root, skills={})
        index_skill(root, "s", ['area: "knowledge"', 'title: "S"', 'router: "R"', *DOORS_META,
                                'org_needs: "use"'])
        index_write(root, "unpackaged/post_x/classes/RLM_A.cls", "class RLM_A {}\n")
        index_write(root, gen.ORG_NEEDS, json.dumps({"version": 1, "needs": {"use": GOOD_NEED}}))
        check("a skill with no references folder is the test's starting point",
              not Path(root, "skills/s/references").exists())
        code, out = index_run("--root", root)
        check("the run makes the folder its first reference file needs",
              code == 0 and Path(root, ORG_FILE).is_file()
              and index_run("--check", "--root", root)[0] == 0, out)
    old_begin = "<!-- BEGIN GENERATED: org needs -->"
    stale = f"{old_begin}\nSTALE-OLD\n{gen.ORG_NEEDS_END}\n"
    with TemporaryDirectory() as root:
        example = f"```\n{stale}```\n"
        block_tree(root, declared='"data"', body=f"# S\n\nIntro.\n\n{example}")
        code, out = index_run("--root", root)
        check("org needs markers inside a code fence are an example, and the run goes ahead",
              code == 0 and example in skill_text(root) and Path(root, ORG_FILE).is_file(), out)
    for label, quoted in {
            "in an indented code block": f"    {old_begin}\n    {gen.ORG_NEEDS_END}\n",
            "in a code span": f"The old `{old_begin}` line.\n",
            "as the start of another marker's name": "<!-- BEGIN GENERATED: org needs-summary -->\n"
            }.items():
        with TemporaryDirectory() as root:
            block_tree(root, declared='"data"', body=f"# S\n\nIntro.\n\n{quoted}")
            code, out = index_run("--root", root)
            check(f"a marker that is not a whole line from the first column is text: {label}",
                  code == 0 and quoted in skill_text(root), out)
    for label, body in {
            "the block the body used to hold": f"# S\n\n{stale}",
            "today's begin marker": f"# S\n\n{gen.ORG_NEEDS_BEGIN}\nx\n{gen.ORG_NEEDS_END}\n",
            "a begin marker with no end": f"# S\n\n{old_begin}\n",
            "an end marker with no begin": f"# S\n\n{gen.ORG_NEEDS_END}\n"}.items():
        for declared in ('"data"', '"none"'):
            with TemporaryDirectory() as root:
                block_tree(root, declared=declared, body=body)
                before = skill_text(root)
                code, out = index_run("--root", root)
                check(f"a SKILL.md with an org needs marker is refused, and nothing written: "
                      f"{label}, declaring {declared}",
                      code == 1 and "skills/s/SKILL.md: holds an org needs marker" in out
                      and "delete the lines" in out and skill_text(root) == before
                      and not Path(root, ORG_FILE).exists(), out)


if __name__ == "__main__":
    harness = Harness("generate_skill_manifest", expected=638)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
