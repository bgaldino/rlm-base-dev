#!/usr/bin/env python
"""Offline checks for scripts/ai/generate_skill_manifest.py and the `--check` drift gate.

The generator rewrites only what the skill tree can prove (ids, paths, sub_skills) and keeps
everything a person wrote. Each group below pins one half of that contract, on a throwaway
tree, so a regression shows up as either lost hand-written content or an undetected drift.

Run: python tests/test_generate_skill_manifest.py   (stdlib only; no org, no network)
"""

import io
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "ai"))

import generate_skill_manifest as gen  # noqa: E402
import skill_manifest  # noqa: E402
from _harness import Harness  # noqa: E402

HEADER = """# a comment above everything
manifest_version: 2

foundations:
  name: rlm-base-dev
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
      path: .cursor/skills/alpha/SKILL.md
      purpose: "Alpha, hand-written"
      consumed_by_pmos: [spec]
      sub_skills:
        - .cursor/skills/alpha/zeta.md
        - docs/references/shared.md
        - .cursor/skills/alpha/gone.md
      tooling:
        # a comment the generator must keep
        - scripts/alpha.py
      caveats:
        - "kept as written"
"""
BETA = """    - id: "beta"
      path: .cursor/skills/wrong/SKILL.md  # a note on path that must survive the rewrite
      purpose: "Beta"
      consumed_by_pmos: []
      provenance: hand-authored
      auto_generated_subfiles:
        - .cursor/skills/beta/generated.md
"""
STALE = """    - id: stale
      path: .cursor/skills/stale/SKILL.md
      purpose: "No folder any more"
      consumed_by_pmos: []
"""


def write(root, rel, text="x\n"):
    path = Path(root, rel)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def tree(root, entries):
    write(root, ".claude/skill-manifest.yml", HEADER + "\n".join(entries) + FOOTER)
    write(root, ".cursor/skills/alpha/SKILL.md", "---\nname: alpha\ndescription: Alpha.\n---\n")
    for name in ("zeta.md", "alpha-notes.md", "deep/nested.md"):
        write(root, f".cursor/skills/alpha/{name}")
    write(root, ".cursor/skills/beta/SKILL.md", "---\nname: beta\ndescription: Beta.\n---\n")
    write(root, ".cursor/skills/beta/generated.md")
    write(root, ".cursor/skills/beta/guide.md")
    write(root, ".cursor/skills/delta/SKILL.md",
          "---\nname: delta\ndescription: >-\n  Delta does \"quoted\" things\n"
          "  across two lines. Use when testing.\n---\n\n# Delta\n")
    write(root, ".cursor/skills/delta/ref/one.md")
    write(root, ".cursor/skills/README.md", "router\n")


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
        subs = [line.strip()[2:] for line in alpha if line.startswith("        - .cursor")
                or line.startswith("        - docs")]
        check("listed sub-files keep their order; new ones follow in path order",
              subs == [".cursor/skills/alpha/zeta.md", "docs/references/shared.md",
                       ".cursor/skills/alpha/alpha-notes.md",
                       ".cursor/skills/alpha/deep/nested.md"], subs)
        check("a listed file inside the folder that no longer exists is dropped",
              ".cursor/skills/alpha/gone.md" not in result.text, alpha)
        check("a listed file outside the folder is kept: no scan can find it",
              "        - docs/references/shared.md" in alpha, alpha)
        beta = entry_of(result.text, "beta")
        check("a wrong path is rewritten to the folder's SKILL.md",
              any(line.startswith("      path: .cursor/skills/beta/SKILL.md") for line in beta), beta)
        check("a quoted id is read as its value, and a comment on path survives",
              "      path: .cursor/skills/beta/SKILL.md  # a note on path that must survive "
              "the rewrite" in beta, beta)
        check("a new sub_skills list goes after consumed_by_pmos",
              beta.index("      sub_skills:") == beta.index("      consumed_by_pmos: []") + 1, beta)
        check("files listed as auto_generated_subfiles are not repeated in sub_skills",
              beta.count("        - .cursor/skills/beta/generated.md") == 1, beta)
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
        check("the new entry reads id, path, purpose, consumed_by_pmos, sub_skills",
              [line.split(":")[0].strip(" -") for line in delta if not line.startswith("        ")]
              == ["id", "path", "purpose", "consumed_by_pmos", "sub_skills"], delta)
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
            '    - id: "beta"\n      path: .cursor/skills/wrong/SKILL.md',
            '    - path: .cursor/skills/wrong/SKILL.md\n      id: beta'),
        "list items at the key's own indent": ALPHA + BETA.replace(
            "        - .cursor/skills/beta/generated.md", "      - .cursor/skills/beta/generated.md"),
        "a path on the next line": ALPHA + BETA.replace(
            "      path: .cursor/skills/wrong/SKILL.md", "      path:\n        .cursor/skills/beta/SKILL.md"),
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
        - .cursor/skills/alpha/zeta.md
        - docs/references/shared.md
        - .cursor/skills/alpha/gone.md
""", "      sub_skills:  # why these\n        - .cursor/skills/alpha/data.json\n")
        tree(root, [inline, BETA.replace("      provenance:", "      sub_skills: []  # none on purpose\n"
                                         "      provenance:")])
        write(root, ".cursor/skills/alpha/data.json", "{}\n")
        (Path(root) / ".cursor/skills/beta/guide.md").unlink()
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        out = gen.render(text, Path(root)).text
        alpha = entry_of(out, "alpha")
        check("a comment on the sub_skills line stays on the regenerated field",
              "      sub_skills:  # why these" in alpha, alpha)
        check("a listed in-folder file that is not markdown but exists is kept",
              "        - .cursor/skills/alpha/data.json" in alpha, alpha)
        beta = entry_of(out, "beta")
        check("an empty list with a comment stays, comment and all",
              "      sub_skills: []  # none on purpose" in beta, beta)


def test_values_it_will_not_write_unquoted():
    with TemporaryDirectory() as root:
        inline = ALPHA.replace("""      sub_skills:
        - .cursor/skills/alpha/zeta.md
        - docs/references/shared.md
        - .cursor/skills/alpha/gone.md
""", "      sub_skills: ['docs/references/shared,guide #1.md']\n")
        tree(root, [inline, BETA])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        result = gen.render(text, Path(root))
        check("a non-empty inline list is left as written and reported",
              entry_of(result.text, "alpha") == entry_of(text, "alpha")
              and any("block list" in p for p in result.problems), result.problems)

    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        write(root, ".cursor/skills/beta/shared: guide.md")
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        result = gen.render(text, Path(root))
        check("a new file whose name would need quoting is refused, not written bare",
              "shared: guide.md" not in result.text
              and any("would need quoting" in p for p in result.problems), result.problems)

    with TemporaryDirectory() as root:
        quoted_path = BETA.replace("      path: .cursor/skills/wrong/SKILL.md  # a note",
                                   "      path: '.cursor/skills/beta/SKILL.md'  # a note")
        tree(root, [ALPHA, quoted_path])
        text = Path(root, ".claude/skill-manifest.yml").read_text()
        beta = entry_of(gen.render(text, Path(root)).text, "beta")
        check("a correct quoted path is left alone",
              "      path: '.cursor/skills/beta/SKILL.md'  # a note on path that must survive "
              "the rewrite" in beta, beta)

    for name in ("true", "123", "no"):
        with TemporaryDirectory() as root:
            tree(root, [ALPHA, BETA])
            write(root, f".cursor/skills/{name}/SKILL.md",
                  f"---\nname: {name}\ndescription: A skill named {name}.\n---\n")
            out = gen.render(Path(root, ".claude/skill-manifest.yml").read_text(), Path(root)).text
            ids = [s["id"] for s in skill_manifest._load_manifest_minimal(out)["foundations"]["skills"]]
            check(f"a skill named {name} is written with a quoted id and read back as a string",
                  f"    - id: '{name}'" in out and name in ids, ids)


def test_git_decides_what_is_in_the_folder():
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        write(root, ".cursor/skills/alpha/node_modules/pkg/README.md")
        subprocess.run(["git", "init", "-q", root], check=True, env=env)
        # The throwaway repo's own exclude file, which git applies like an ignore file.
        write(root, os.path.join(".git", "info", "exclude"), "node_modules/\n")
        out = gen.render(Path(root, ".claude/skill-manifest.yml").read_text(), Path(root)).text
        check("a gitignored .md is not listed", "node_modules" not in out, entry_of(out, "alpha"))
        check("an untracked file that is not ignored is listed: it is about to be committed",
              "        - .cursor/skills/alpha/alpha-notes.md" in entry_of(out, "alpha"),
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
            write(root, ".cursor/skills/gamma/SKILL.md", front)
            text = Path(root, ".claude/skill-manifest.yml").read_text()
            result = gen.render(text, Path(root))
            again = gen.render(result.text, Path(root))
            check(f"{label}: no entry and no blank purpose is written, and the problem persists",
                  "id: gamma" not in result.text and "purpose: ''" not in result.text
                  and any("gamma" in p for p in result.problems)
                  and any("gamma" in p for p in again.problems), result.problems)

    with TemporaryDirectory() as root:
        tree(root, [ALPHA, BETA])
        write(root, ".cursor/skills/gamma/SKILL.md",
              "---\nname: gamma\ndescription: A new skill.\n---\n")
        write(root, ".cursor/skills/gamma/quick start.md")
        try:
            result = gen.render(Path(root, ".claude/skill-manifest.yml").read_text(), Path(root))
        except ValueError as exc:
            check("a new skill with an unquotable file name is reported, not raised", False, exc)
        else:
            check("a new skill with an unquotable file name is reported, not raised, and the "
                  "other entries are still regenerated",
                  "id: gamma" not in result.text
                  and any("gamma" in p and "would need quoting" in p for p in result.problems)
                  and any(line.startswith("      path: .cursor/skills/beta/SKILL.md")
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
        check("--check passes once the list is regenerated", ok is True, out)
        write(root, ".cursor/skills/beta/new-guide.md")
        ok, out = gate()
        check("a sub-file added without regenerating fails it again",
              ok is False and "beta" in out, out)


if __name__ == "__main__":
    harness = Harness("generate_skill_manifest", expected=60)
    check = harness.check
    sys.exit(harness.run_groups(globals()))
