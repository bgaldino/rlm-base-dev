#!/usr/bin/env python
"""Offline checks for scripts/ai/propose_skill_doors.py, the first-pass door proposal.

`propose(text)` reads a skill's markdown and returns the `full_doors` value its commands imply:
`build` for anything that builds or flows an org (cci, the build harness), `workstation` for
anything that runs a local tool (sf, python scripts, sfdmu), else `knowledge`. Only fenced code,
inline code that starts with a command or a repo script path, and lines that begin with a
command count, and only whole words, so prose and look-alike words never raise a label. In a
`.py` helper only the string arguments of subprocess-style calls count.

Run: python tests/test_propose_skill_doors.py   (stdlib only; no org, no network)
"""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "ai"))

import propose_skill_doors as prop  # noqa: E402
from _harness import Harness  # noqa: E402


def test_commands_set_the_door():
    check("cci in inline code is build", prop.propose("run `cci flow run x`"), "build")
    check("a bare harness script line is build",
          prop.propose("python scripts/build_harness/harness.py run"), "build")
    check("a bare python-prefixed script line is workstation",
          prop.propose("python scripts/ai/query_erd.py"), "workstation")
    check("a bare sfdmu line is workstation", prop.propose("sfdmu run --path x"), "workstation")
    check("a bare sh line is workstation", prop.propose("sh run.sh"), "workstation")
    check("a bare sf line is workstation", prop.propose("sf data query -q ..."), "workstation")
    check("the build harness in a fence is build",
          prop.propose("```bash\npython scripts/build_harness/harness.py run\n```"), "build")
    check("a repo script in a fence is workstation",
          prop.propose("```\npython scripts/ai/query_erd.py\n```"), "workstation")
    check("sf in inline code is workstation", prop.propose("`sf data query -q ...`"), "workstation")
    check("build wins over workstation",
          prop.propose("`sf org list` then `cci task run y`"), "build")


def test_no_false_hits():
    check("words and prose are knowledge",
          prop.propose("Plain guidance, sfdmu and scientific words"), "knowledge")
    check("sf inside a word is not sf", prop.propose("`transfer` and `sfdmu_plan`"), "knowledge")
    check("cci in a path segment word is not cci", prop.propose("`.cursor/skills/cci-orchestration/x.md`"), "knowledge")
    check("cci in prose outside code is ignored", prop.propose("Ask whether cci is installed."),
          "knowledge")
    check("empty text is knowledge", prop.propose(""), "knowledge")


def test_inline_code_counts_only_when_it_starts_with_a_command():
    check("inline prose that merely contains the word node is not a command",
          prop.propose("Each `leaf node of the tree` is a record."), "knowledge")
    check("inline prose that merely contains the word git is not a command",
          prop.propose("the `commit git history` shows it"), "knowledge")
    check("an inline command still counts", prop.propose("run `node build.js`"), "workstation")
    check("an inline repo script path still counts", prop.propose("see `scripts/x/y.py`"),
          "workstation")


def test_fence_toggle_remembers_the_opening_marker():
    check("a tilde line inside a backtick block does not close it",
          prop.propose("```\n~~~\ncci task run x\n```"), "build")
    check("a backtick line inside a tilde block does not close it",
          prop.propose("~~~\n```\nsf org list\n~~~"), "workstation")
    check("text after the matching close is prose again",
          prop.propose("```\nplain\n```\nask about cci here"), "knowledge")
    check("a tilde line inside a backtick block is not itself read as prose after it",
          prop.propose("```\n~~~\n```\nask about cci here"), "knowledge")


def test_only_shell_like_fences_are_commands():
    for lang in ("bash", "sh", "shell", "zsh", "console", ""):
        check(f"a {lang or 'unlabeled'} fence is read as shell",
              prop.propose(f"```{lang}\ncci task run x\n```"), "build")
    for lang in ("json", "python", "yaml", "text", "sql"):
        check(f"a {lang} fence is not read as shell",
              prop.propose(f"```{lang}\ncci task run x\npython scripts/a.py\n```"), "knowledge")
    check("prose after a non-shell fence is still read",
          prop.propose("```json\n{}\n```\nrun `sf org list`"), "workstation")


def test_py_files_count_only_subprocess_style_string_arguments():
    comment = '"""Docstring: run cci flow."""\n# calls sf and cci here\nx = "git"\n'
    call = 'import subprocess\nsubprocess.run(["sf", "org", "list"], check=True)\n'
    check("a comment, a docstring and a plain string naming a tool do not count",
          prop.propose_python(comment), "knowledge")
    check("a subprocess list argument naming sf counts as workstation",
          prop.propose_python(call), "workstation")
    check("a subprocess string argument naming cci counts as build",
          prop.propose_python('import subprocess\nsubprocess.check_call("cci flow run x")\n'),
          "build")
    check("a file that does not parse proposes knowledge",
          prop.propose_python("def (:\n"), "knowledge")
    with TemporaryDirectory() as root:
        skills = Path(root, "s")
        (skills / "a").mkdir(parents=True)
        (skills / "b").mkdir()
        for name, body in (("a", comment), ("b", call)):
            (skills / name / "SKILL.md").write_text("# T\n", encoding="utf-8")
            (skills / name / "tool.py").write_text(body, encoding="utf-8")
        check("proposals reads a .py helper by its subprocess calls only",
              prop.proposals(skills), [("a", "knowledge"), ("b", "workstation")])


def test_proposals_read_sub_files():
    with TemporaryDirectory() as root:
        skills = Path(root, ".cursor/skills")
        (skills / "a").mkdir(parents=True)
        (skills / "b").mkdir()
        (skills / "a/SKILL.md").write_text("# A\n\nprose only\n", encoding="utf-8")
        (skills / "a/more.md").write_text("```\ncci task run z\n```\n", encoding="utf-8")
        (skills / "b/SKILL.md").write_text("# B\n\nprose only\n", encoding="utf-8")
        rows = prop.proposals(skills)
        check("a sub-file's command raises its skill", rows, [("a", "build"), ("b", "knowledge")])


if __name__ == "__main__":
    harness = Harness("propose_skill_doors", expected=41)
    check = harness.equal
    sys.exit(harness.run_groups(globals()))
